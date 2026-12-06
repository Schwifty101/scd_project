"""M10 scoring model server. Order: fine-tuned local model -> hosted (idea_common.llm; stub = heuristic)."""
from __future__ import annotations

import json
import logging
import os
import time

from fastapi import Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field, ValidationError, field_validator

from idea_common import llm
from idea_common.schemas import DimensionScore, ScoreRequest
from idea_common.svc import make_app

from . import backends
from .heuristic import heuristic

log = logging.getLogger("scorer")
app = make_app("scorer", ready=lambda: True)

REQS = Counter("scorer_requests_total", "score requests", ["backend"])
FALLBACKS = Counter("scorer_fallbacks_total", "fallbacks to hosted", ["reason"])
LAT = Histogram("scorer_latency_seconds", "score latency", ["backend"])
_fallbacks: dict[str, int] = {}


_CONF_WORDS = {"very low": 0.15, "low": 0.3, "moderate": 0.6, "medium": 0.6, "high": 0.85, "very high": 0.95}


class ModelOut(BaseModel):
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = []
    reason: str = ""

    # Real models sometimes answer "moderate" / "80%" / "0.8" (string). Coerce harmless formatting; ranges stay strict.
    @field_validator("score", "confidence", mode="before")
    @classmethod
    def _num(cls, v, info):
        if isinstance(v, str):
            s = v.strip().lower().rstrip("%").strip()
            if info.field_name == "confidence" and s in _CONF_WORDS:
                return _CONF_WORDS[s]
            v = float(s)  # ValueError -> pydantic ValidationError
            if info.field_name == "confidence" and 1 < v <= 100:
                v /= 100
        elif info.field_name == "confidence" and isinstance(v, (int, float)) and 1 < v <= 100:
            v = v / 100  # 80 meaning 80%
        return v


def rubric_ref(req: ScoreRequest) -> tuple[str, str, str]:
    """-> (name, version, anchors text)."""
    r = req.rubric
    if isinstance(r, dict):
        anchors = "\n".join(f"{k}: {v}" for k, v in (r.get("anchors") or {}).items())
        ver = str(r.get("version", "v1"))
        return r.get("dimension", req.dimension), ver if ver.startswith("v") else f"v{ver}", anchors
    return str(r), "v?", ""


def build_messages(req: ScoreRequest, with_rubric: bool = False) -> list[dict]:
    """Guide prompt format. with_rubric appends anchors for models that were not trained on the rubric."""
    name, ver, anchors = rubric_ref(req)
    system = f"Score the idea on {req.dimension} using rubric {name}@{ver}. Reply with JSON only."
    if with_rubric and anchors:
        system += f"\nRUBRIC ANCHORS (0-5):\n{anchors}\nJSON keys: score, confidence, evidence_ids, reason."
    ev = "\n".join(f"[{e.evidence_id}] {e.quote}" for e in req.evidence)
    user = f"IDEA: {req.idea}\nEVIDENCE:\n{ev}\nFEATURES: {json.dumps(req.features, sort_keys=True, default=str)}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def parse(text: str) -> ModelOut:
    return ModelOut.model_validate(llm.extract_json(text))  # ValueError/JSONDecodeError/ValidationError


def _fallback(reason: str):
    _fallbacks[reason] = _fallbacks.get(reason, 0) + 1
    FALLBACKS.labels(reason).inc()
    log.warning("scorer fallback to hosted: %s", reason)


def _hosted(req: ScoreRequest) -> ModelOut:
    ev = [e.model_dump() for e in req.evidence]
    stub = heuristic(req.dimension, ev, req.features, req.profile.model_dump() if req.profile else None)
    msgs = build_messages(req, with_rubric=True)
    nudge = ("\nYOUR PREVIOUS REPLY WAS INVALID. Reply with ONLY a JSON object: score (number 0-5), confidence "
             "(number 0-1, not words), evidence_ids (list of ids copied from EVIDENCE), reason (string).")
    for attempt in (1, 2):  # invalid output -> retry once with an explicit correction, then give up (abstain upstream)
        text = llm.complete(msgs[0]["content"], msgs[1]["content"] + (nudge if attempt == 2 else ""), agent="scorer", stub=stub)
        try:
            return parse(text)
        except (ValueError, ValidationError) as e:
            _fallback(f"hosted_invalid_output_attempt{attempt}:{type(e).__name__}")
            if attempt == 2:
                raise


def _finalize(req: ScoreRequest, out: ModelOut, model: str) -> DimensionScore:
    known = {e.evidence_id for e in req.evidence}
    ids = [i for i in dict.fromkeys(out.evidence_ids) if i in known]  # drop unknown ids
    _, ver, _ = rubric_ref(req)
    abst = not ids
    return DimensionScore(dimension=req.dimension, score=0 if abst else out.score,
                          confidence=0 if abst else out.confidence, evidence_ids=ids, features=req.features,
                          reason=out.reason if not abst else (out.reason or "no valid evidence ids"),
                          rubric_version=ver, model=model, abstained=abst)


def _abstain(req: ScoreRequest, why: str, model: str) -> DimensionScore:
    return DimensionScore(dimension=req.dimension, score=0, confidence=0, features=req.features, reason=why,
                          rubric_version=rubric_ref(req)[1], model=model, abstained=True)


@app.post("/score", response_model=DimensionScore)
def score(req: ScoreRequest) -> DimensionScore:
    t0 = time.time()
    backend = "hosted"
    out = None
    if backends.local_available():
        backend = "local"
        for attempt in (1, 2):  # invalid JSON -> retry once
            try:
                out = parse(backends.local_generate(build_messages(req)))
                break
            except (ValueError, ValidationError) as e:
                _fallback(f"invalid_output_attempt{attempt}:{type(e).__name__}")
            except Exception as e:  # noqa: BLE001  llama-cpp missing / load or runtime failure
                _fallback(f"local_unavailable:{type(e).__name__}")
                break
        if out is None:
            backend = "hosted"
    elif os.getenv("MODEL_PATH"):
        _fallback("model_file_missing")
    model = os.getenv("MODEL_NAME", "scorer-lora@v1") if backend == "local" else (
        f"hosted:{llm.model_name()}" if llm.backend() != "stub" else "hosted:stub-heuristic")
    if out is None:
        try:
            out = _hosted(req)
        except Exception as e:  # noqa: BLE001
            REQS.labels("error").inc()
            return _abstain(req, f"scorer failed: {type(e).__name__}: {e}"[:200], model)
    REQS.labels(backend).inc()
    LAT.labels(backend).observe(time.time() - t0)
    return _finalize(req, out, model)


@app.get("/fallbacks")
def fallbacks():
    return {"total": sum(_fallbacks.values()), "by_reason": _fallbacks}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
