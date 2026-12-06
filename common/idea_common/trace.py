"""Best-effort trace emitter: JSON line to stdout + POST to agentops. Never raises, never blocks the caller long."""
from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime, timezone

import httpx

_step = {}
_lock = threading.Lock()


def next_step(run_id: str) -> int:
    with _lock:
        _step[run_id] = _step.get(run_id, 0) + 1
        return _step[run_id]


def emit(run_id: str, agent: str, kind: str = "decision", **kw) -> dict:
    rec = {"run_id": run_id, "step_id": next_step(run_id), "agent": agent, "kind": kind,
           "ts": datetime.now(timezone.utc).isoformat(), **kw}
    print(json.dumps(rec, default=str), file=sys.stdout, flush=True)
    url = os.getenv("AGENTOPS_URL")
    if url and run_id:
        try:
            httpx.post(f"{url}/trace", json=rec, timeout=2)
        except Exception:  # noqa: BLE001  # ponytail: drop trace on agentops outage, stdout copy remains
            pass
    return rec
