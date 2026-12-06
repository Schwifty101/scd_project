"""M6 Knowledge Base service."""
from __future__ import annotations

import hashlib
import json
import os
import time

from fastapi import HTTPException
from pydantic import BaseModel

from idea_common import trace
from idea_common.schemas import Card, SearchRequest, SearchResponse
from idea_common.svc import make_app

from . import core, db

app = make_app("kb", ready=db.ok)
_redis = None  # tests inject fakeredis via set_redis()


def set_redis(r) -> None:
    global _redis
    _redis = r


def get_redis():
    global _redis
    if _redis is None and os.getenv("REDIS_URL"):
        import redis
        _redis = redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=1)
    return _redis


@app.on_event("startup")
def _startup():
    try:
        db.migrate()
    except Exception as e:  # noqa: BLE001  # ponytail: /ready retries migrate if DB comes up late
        print("migrate failed:", e)


class IngestRequest(BaseModel):
    cards: list[Card]
    source: str = ""


class Niche(BaseModel):
    id: str
    name: str
    size: int = 0
    trend_slope: float = 0.0
    label: str = "flat"
    top_terms: list[str] = []
    monthly: list[dict] = []
    gaps: list[dict] = []


class NicheReplace(BaseModel):
    niches: list[Niche]


@app.post("/ingest")
def ingest(req: IngestRequest, run_id: str = ""):
    t = time.time()
    out = core.ingest(req.cards, req.source)
    if run_id:
        trace.emit(run_id, "kb", "tool_call", tool="kb.ingest", output=out, latency_ms=int((time.time() - t) * 1000))
    return out


@app.post("/search", response_model=SearchResponse)
def search(req: SearchRequest, run_id: str = ""):
    t, hit = time.time(), False
    r = get_redis()
    key = "kb:search:" + hashlib.sha1(
        json.dumps([req.model_dump(), core.count()], sort_keys=True).encode()).hexdigest()  # count = index version
    res = None
    if r is not None:
        try:
            raw = r.get(key)
            if raw:
                res, hit = SearchResponse.model_validate_json(raw), True
        except Exception:  # noqa: BLE001  # cache is optional
            pass
    if res is None:
        res = core.search(req)
        if r is not None:
            try:
                r.set(key, res.model_dump_json(), ex=600)
            except Exception:  # noqa: BLE001
                pass
    if run_id:
        trace.emit(run_id, "kb", "tool_call", tool="kb.search", input=req.model_dump(),
                   output={"n": len(res.items), "n_sources": res.n_sources}, cache_hit=hit,
                   latency_ms=int((time.time() - t) * 1000))
    return res


@app.get("/cards/export")
def export(offset: int = 0, limit: int = 500) -> list[Card]:
    return core.export(offset, min(limit, 2000))


@app.get("/cards/{card_id}")
def card(card_id: str) -> Card:
    c = core.get_card(card_id)
    if not c:
        raise HTTPException(404, "card not found")
    return c


@app.get("/stats")
def stats():
    return core.stats()


@app.post("/niches/replace")
def niches_replace(req: NicheReplace):
    return {"replaced": core.replace_niches([n.model_dump() for n in req.niches])}


@app.get("/niches")
def niches():
    return core.list_niches()
