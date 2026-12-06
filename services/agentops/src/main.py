"""M13 AgenticOps: trace sink, metrics, dashboard, registry, drift."""
from __future__ import annotations

import os

from fastapi import HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from idea_common.schemas import TraceRecord
from idea_common.svc import make_app
from pydantic import BaseModel

from . import budget, drift, metrics, registry
from .dashboard import HTML
from .store import Store

app = make_app("agentops")
store = Store()


@app.post("/trace")
def post_trace(rec: TraceRecord):
    try:
        store.append(rec.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


@app.get("/runs")
def runs():
    return store.index()


@app.get("/runs/{run_id}/trace")
def run_trace(run_id: str):
    r = store.records(run_id)
    if r is None:
        raise HTTPException(404, "unknown run")
    return r


@app.get("/runs/{run_id}/cost")
def run_cost(run_id: str):
    r = store.records(run_id)
    if r is None:
        raise HTTPException(404, "unknown run")
    t = budget.totals(r)
    cap = {k: v for k, v in {"tokens": os.getenv("CAP_TOKENS"), "steps": os.getenv("CAP_STEPS"),
                             "pages": os.getenv("CAP_PAGES"), "cost_usd": os.getenv("CAP_COST_USD")}.items() if v}
    return {"run_id": run_id, **t, "budget": budget.check(t, {k: float(v) for k, v in cap.items()}) if cap else None}


@app.get("/metrics", response_class=PlainTextResponse)
def prom():
    return metrics.prometheus(metrics.compute(store.runs))


@app.get("/metrics.json")
def metrics_json():
    m = metrics.compute(store.runs)
    m["steps"] = {f"{a}/{k}": n for (a, k), n in m["steps"].items()}
    m["latency"] = {a: {"count": len(v), "avg_ms": sum(v) / len(v)} for a, v in m["latency"].items()}
    return m


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    return HTML


@app.get("/registry")
def get_registry():
    return registry.scan()


@app.post("/registry/snapshot")
def registry_snapshot():
    return registry.snapshot()


class SnapshotIn(BaseModel):
    kb_stats: dict
    verdict_distribution: dict | None = None


@app.post("/drift/snapshot")
def drift_snapshot(b: SnapshotIn):
    return drift.add_snapshot(b.kb_stats, b.verdict_distribution)


@app.get("/drift")
def get_drift():
    return drift.report()
