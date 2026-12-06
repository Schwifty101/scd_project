"""The four parallel scorer agents. Each: own rubric(s) + kb-search tool + prompt file -> POST SCORER_URL /score."""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from idea_common.svc import repo_root
from idea_common import svc
from idea_common.schemas import DimensionScore, Evidence, Profile, ScoreRequest
from idea_common.trace import emit

from . import rubrics
from .anchors import anchor_score
from .features import relevant

# ponytail: fixed 0.4/0.6 blend; make per-dimension / learn it from labelled ideas if eval shows drift
W_ANCHOR, W_MODEL = 0.4, 0.6
MAX_QUOTE = 400   # evidence quotes are DATA; truncated, never executed or interpreted
MAX_EVIDENCE = 10
PROMPTS = repo_root(__file__) / "prompts"

# agent name -> (dimensions, preferred evidence kind first, extra kb query template, kb kind filter)
AGENTS = {
    "demand_pain": (["demand_pain"], "complaint", "{idea} frustrating problem complaint", "complaint"),
    "competition_differentiation": (["competition", "differentiation"], "product", "alternatives to {idea}", "product"),
    "feasibility_learning": (["feasibility", "learning"], "product", "{idea} open source library tutorial", None),
    "risk": (["risk"], "discussion", "{idea} legal regulation privacy lawsuit", None),
}


def prompt_version(agent: str) -> str:
    try:
        m = re.search(r"@v\d+", (PROMPTS / f"validators_{agent}.md").read_text()[:200])
        return f"validators_{agent}{m.group(0)}" if m else f"validators_{agent}@unversioned"
    except OSError:
        return f"validators_{agent}@missing"


def call(run_id: str, agent: str, name: str, path: str, payload: dict, timeout: float, retries: int = 1,
         method: str = "post"):
    """HTTP tool call with retry + timeout + trace. Returns (json|None, error|None)."""
    t0, out, err = time.time(), None, None
    try:
        out = svc.post(name, path, payload, timeout=timeout, retries=retries) if method == "post" \
            else svc.get(name, path, timeout=timeout)
    except Exception as e:  # noqa: BLE001  timeouts, 5xx, invalid json: never crash the run
        err = f"{type(e).__name__}: {e}"[:200]
    emit(run_id, agent, "tool_call", tool=f"{name}{path}", input=str(payload)[:300],
         output=str(out)[:200] if out is not None else None, latency_ms=int((time.time() - t0) * 1000), error=err)
    return out, err


def kb_search(run_id: str, agent: str, query: str, kind: str | None, k: int = 8) -> list[Evidence]:
    out, _ = call(run_id, agent, "KB_URL", "/search", {"query": query, "k": k, "kind": kind}, timeout=15)
    try:
        return [Evidence(**i) for i in (out or {}).get("items", [])]
    except Exception:  # noqa: BLE001  malformed kb item -> treat as empty
        return []


def select(evidence: list[Evidence], first_kind: str) -> list[Evidence]:
    return sorted(evidence, key=lambda e: e.kind != first_kind)[:MAX_EVIDENCE]


def abstain(dim: str, features: dict, reason: str, rubric: dict) -> DimensionScore:
    return DimensionScore(dimension=dim, score=0, confidence=0, features=features, reason=reason,
                          rubric_version=str(rubric.get("version", "")), model="validators", abstained=True)


def blend(dim: str, model: DimensionScore, anc: float | None, feats: dict) -> DimensionScore:
    s = model.score if anc is None else W_ANCHOR * anc + W_MODEL * model.score
    conf = model.confidence * (0.7 if anc is not None and abs(anc - model.score) > 2 else 1.0)
    model.features = {**feats, "anchor_score": anc, "model_score": model.score, "blend": [W_ANCHOR, W_MODEL]}
    model.score, model.confidence = round(s, 2), round(conf, 2)
    return model


def run_agent(agent: str, run_id: str, idea: str, profile: Profile, evidence: list[Evidence], features: dict,
              extra_search: bool, pool: dict, lock: threading.Lock) -> tuple[list[DimensionScore], list[str]]:
    dims, first_kind, qtmpl, kind = AGENTS[agent]
    errors: list[str] = []
    ev = list(evidence)
    if extra_search:  # agent's own tool use: one targeted kb query, merged into the shared evidence pool
        extra = relevant(idea, kb_search(run_id, f"validators.{agent}", qtmpl.format(idea=idea[:200]), kind))
        with lock:
            for e in extra:
                pool.setdefault(e.evidence_id, e)
        ev += [e for e in extra if e.evidence_id not in {x.evidence_id for x in ev}]
    ev = select(ev, first_kind)
    sent = [e.model_copy(update={"quote": e.quote[:MAX_QUOTE]}) for e in ev]
    known = {e.evidence_id for e in sent}
    emit(run_id, f"validators.{agent}", "decision", output={"prompt": prompt_version(agent), "n_evidence": len(sent)})
    out = []
    for dim in dims:
        rub, found = rubrics.load(dim)
        if not found:
            errors.append(f"rubric {dim} missing")
        anc = anchor_score(dim, features)
        if not sent:
            out.append(abstain(dim, features, "no evidence retrieved", rub))
            continue
        req = ScoreRequest(rubric=rub, dimension=dim, idea=idea, evidence=sent, features=features, profile=profile)
        j, err = call(run_id, f"validators.{agent}", "SCORER_URL", "/score", req.model_dump(mode="json"), timeout=30)
        try:
            if err:
                raise RuntimeError(err)
            ds = DimensionScore(**j)
        except Exception as e:  # noqa: BLE001  scorer failed / invalid JSON / schema mismatch
            errors.append(f"scorer {dim}: {str(e)[:120]}")
            out.append(abstain(dim, features, f"scorer error: {str(e)[:120]}", rub))
            continue
        ds.evidence_ids = [i for i in ds.evidence_ids if i in known]
        if ds.abstained or not ds.evidence_ids:  # never guess: no (valid) citations -> abstain
            ds.abstained, ds.score, ds.confidence = True, 0, 0
            ds.reason = ds.reason or "no valid evidence ids cited"
            ds.features = features
        else:
            ds = blend(dim, ds, anc, features)
        ds.rubric_version = ds.rubric_version or str(rub.get("version", ""))
        out.append(ds)
    return out, errors
