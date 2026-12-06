"""Pure eval logic: loading, confusion matrix, agreement, false-GO, offline scoring."""
from __future__ import annotations

import importlib
import json
from pathlib import Path

LABELS = ["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]


def load_jsonl(path) -> list[dict]:
    """JSONL; lines starting with # are comments (labelled_ideas.jsonl has a DRAFT header)."""
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip() and not x.startswith("#")]


def confusion(pairs: list[tuple[str, str]]) -> dict:
    """pairs = (human, predicted) -> m[human][predicted]"""
    m = {h: {p: 0 for p in LABELS} for h in LABELS}
    for h, p in pairs:
        m[h][p if p in LABELS else "INSUFFICIENT_EVIDENCE"] += 1
    return m


def agreement(pairs) -> float:
    return sum(h == p for h, p in pairs) / len(pairs) if pairs else 0.0


def false_go(pairs) -> int:
    """The dangerous error: predicted GO where the human said NO-GO."""
    return sum(1 for h, p in pairs if p == "GO" and h == "NO-GO")


def matrix_md(m: dict) -> str:
    o = ["| human \\ predicted | " + " | ".join(LABELS) + " |", "|---|" + "---|" * len(LABELS)]
    o += [f"| {h} | " + " | ".join(str(m[h][p]) for p in LABELS) + " |" for h in LABELS]
    return "\n".join(o)


def make_engine_fn(verdict_url: str | None = None, engine: str | None = None):
    """verdict_fn(request_dict) -> verdict_dict, via HTTP /verdict or import 'module:func'."""
    if engine:
        mod, fn = engine.split(":")
        return getattr(importlib.import_module(mod), fn)
    import httpx

    def f(req: dict) -> dict:
        r = httpx.post(f"{verdict_url.rstrip('/')}/verdict", json=req, timeout=30)
        r.raise_for_status()
        return r.json()
    return f


def offline_predict(ideas: list[dict], recorded: dict[str, dict], verdict_fn, config: dict | None = None) -> dict:
    """Score recorded DimensionScores+Gates through the verdict engine. -> {id: {verdict, score}} (skips unrecorded)."""
    out = {}
    for it in ideas:
        rec = recorded.get(it["id"])
        if not rec:
            continue
        req = {"idea_id": it["id"], "profile": it["profile"], "scores": rec["scores"], "gates": rec["gates"]}
        if config:  # verdict engine reads thresholds under cfg["thresholds"]; top-level T_go etc. would be ignored
            req["config"] = {"thresholds": {k: config[k] for k in ("T_go", "T_no", "floor") if k in config}}
        v = verdict_fn(req)
        out[it["id"]] = {"verdict": v["verdict"], "score": v.get("score")}
    return out


def summarize(ideas: list[dict], preds: dict[str, str]) -> dict:
    pairs = [(i["human_verdict"], preds[i["id"]]) for i in ideas if i["id"] in preds]
    dist = {k: 0 for k in LABELS}
    for _, p in pairs:
        dist[p if p in LABELS else "INSUFFICIENT_EVIDENCE"] += 1
    return {"n": len(pairs), "agreement": round(agreement(pairs), 4), "false_go": false_go(pairs),
            "false_go_ids": [i["id"] for i in ideas if preds.get(i["id"]) == "GO" and i["human_verdict"] == "NO-GO"],
            "confusion": confusion(pairs), "predicted_distribution": dist}
