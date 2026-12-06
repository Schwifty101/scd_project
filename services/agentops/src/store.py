"""JSONL trace store (docs/decisions/0004). Records kept in memory too; reloaded from TRACE_DIR on start."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from . import budget


class Store:
    def __init__(self, trace_dir: str | None = None):
        self.dir = Path(trace_dir or os.getenv("TRACE_DIR", "./traces"))
        self.dir.mkdir(parents=True, exist_ok=True)
        self.runs: dict[str, list[dict]] = {}
        self.lock = threading.Lock()
        for f in sorted(self.dir.glob("*.jsonl")):  # ponytail: full reload, fine for course-scale traces
            self.runs[f.stem] = [json.loads(line) for line in f.read_text().splitlines() if line.strip()]

    def append(self, rec: dict) -> None:
        rid = rec["run_id"]
        if not rid or "/" in rid or ".." in rid:
            raise ValueError("bad run_id")
        with self.lock:
            with open(self.dir / f"{rid}.jsonl", "a") as f:
                f.write(json.dumps(rec, default=str) + "\n")
            self.runs.setdefault(rid, []).append(rec)

    def records(self, rid: str) -> list[dict] | None:
        return self.runs.get(rid)

    def summary(self, rid: str) -> dict:
        recs = self.runs[rid]
        t = budget.totals(recs)
        return {"run_id": rid, "cost": t["cost_usd"], "latency_ms": sum(r.get("latency_ms") or 0 for r in recs),
                "status": status(recs), "steps": len(recs), "tokens": t["tokens"], "verdict": verdict_of(recs)}

    def index(self) -> list[dict]:
        return [self.summary(r) for r in self.runs]


def verdict_of(recs: list[dict]) -> str | None:
    for r in reversed(recs):
        o = r.get("output")
        if r.get("tool") == "verdict" or r.get("agent") == "verdict":
            if isinstance(o, dict) and isinstance(o.get("verdict"), str):
                return o["verdict"]
    return None


def status(recs: list[dict]) -> str:
    if verdict_of(recs):
        return "done"
    if any(r.get("error") and "fallback" not in str(r["error"]).lower() for r in recs):
        return "error"
    return "running"
