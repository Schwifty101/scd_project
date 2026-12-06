"""Replay a stored run's verdict decision from recorded tool outputs.
python -m src.replay <run_id> [--trace-dir DIR] [--verdict-url URL | --engine module:func]"""
from __future__ import annotations

import argparse
import importlib
import json
import os
from pathlib import Path

LABELS = {"GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"}


def load(run_id: str, trace_dir: str) -> list[dict]:
    p = Path(trace_dir) / f"{run_id}.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def recorded_verdict(recs: list[dict]) -> dict | None:
    for r in reversed(recs):
        o = r.get("output")
        if isinstance(o, dict) and o.get("verdict") in LABELS:
            return o
    return None


def build_request(recs: list[dict]) -> dict:
    """Prefer the recorded verdict-call input (a VerdictRequest); else assemble from validate/score tool outputs."""
    for r in recs:
        i = r.get("input")
        if r.get("tool") == "verdict" and isinstance(i, dict) and "scores" in i and "gates" in i:
            return i
    scores, gates, profile = {}, None, None
    for r in (x for x in recs if x.get("kind") == "tool_call"):  # recorded order, later outputs win
        o, i = r.get("output"), r.get("input")
        if isinstance(i, dict) and isinstance(i.get("profile"), dict):
            profile = i["profile"]
        if not isinstance(o, dict):
            continue
        for s in o.get("scores", []) if isinstance(o.get("scores"), list) else []:
            scores[s["dimension"]] = s
        if "dimension" in o and "score" in o:
            scores[o["dimension"]] = o
        if isinstance(o.get("gates"), dict) and "n_sources" in o["gates"]:
            gates = o["gates"]
    if not scores or gates is None or profile is None:
        raise ValueError("trace lacks recorded scores/gates/profile; cannot replay")
    return {"profile": profile, "scores": list(scores.values()), "gates": gates}


def http_verdict(url: str):
    def f(req: dict) -> dict:
        import httpx
        r = httpx.post(f"{url.rstrip('/')}/verdict", json=req, timeout=30)
        r.raise_for_status()
        return r.json()
    return f


def replay(recs: list[dict], verdict_fn) -> dict:
    rec = recorded_verdict(recs)
    new = verdict_fn(build_request(recs))
    diff = {k: {"recorded": (rec or {}).get(k), "replayed": new.get(k)}
            for k in ("verdict", "score", "confidence", "stability")
            if (rec or {}).get(k) != new.get(k)}
    return {"match": not diff, "diff": diff, "recorded_verdict": (rec or {}).get("verdict"),
            "replayed_verdict": new.get("verdict")}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("run_id")
    p.add_argument("--trace-dir", default=os.getenv("TRACE_DIR", "./traces"))
    p.add_argument("--verdict-url", default=os.getenv("VERDICT_URL", "http://verdict:8000"))
    p.add_argument("--engine", help="module:func taking a VerdictRequest dict (used instead of HTTP)")
    a = p.parse_args()
    if a.engine:
        mod, fn = a.engine.split(":")
        fn = getattr(importlib.import_module(mod), fn)
    else:
        fn = http_verdict(a.verdict_url)
    out = replay(load(a.run_id, a.trace_dir), fn)
    print(json.dumps(out, indent=2))
    raise SystemExit(0 if out["match"] else 1)


if __name__ == "__main__":
    main()
