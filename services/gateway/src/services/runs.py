import json
import logging
import uuid

import httpx
from fastapi import HTTPException
from idea_common.svc import url

from ..db import db
from ..repositories import ideas as ideas_repo
from ..repositories import runs as runs_repo
from . import cache, clients, results, users
from .state import CACHE_HITS, CACHE_MISSES, RUNS_STARTED

log = logging.getLogger("gateway")


def start(uid: str, type_: str, text: str, budget: float | None):
    """Returns (body, cache_header). validate creates an idea row; HIT replays a stored result without calling the orchestrator."""
    clients.input_rail(text)
    profile = users.get_profile(uid)
    k = cache.key(type_, text, profile)
    hit = cache.get(k)
    with db() as c:
        iid = ideas_repo.create_idea(c, uid, text, "own") if type_ == "validate" else None
        if iid:
            ideas_repo.add_version(c, iid, 1, text)
    if hit:
        CACHE_HITS.inc()
        run_id = "c-" + uuid.uuid4().hex[:12]
        with db() as c:
            runs_repo.upsert_run(c, run_id, uid, type_, iid)
        cache.remember_orch(run_id, hit["orch_run"])
        results.persist(run_id, iid, 1, type_, hit["result"], store_cache=False)
        return {"run_id": run_id, "idea_id": iid, "cached": True}, "HIT"
    CACHE_MISSES.inc()
    prof = {k2: v for k2, v in profile.items() if k2 != "user_id"} | {"user_id": uid}
    payload = {"type": type_, "idea": text if type_ == "validate" else "", "niche": text if type_ == "discover" else "",
               "profile": prof, "idea_id": iid, "user_id": uid, "budget_usd": budget}
    try:
        run_id = clients.orch("POST", "/runs", payload)["run_id"]
    except Exception:
        if iid:
            with db() as c:
                ideas_repo.delete_idea(c, iid)
        raise
    RUNS_STARTED.labels(type_).inc()
    with db() as c:
        runs_repo.upsert_run(c, run_id, uid, type_, iid)
    cache.remember_run(run_id, k)
    return {"run_id": run_id, "idea_id": iid}, "MISS"


def owned(run_id: str, uid: str) -> dict:
    with db() as c:
        r = runs_repo.get_run(c, run_id)
    if not r or r["user_id"] not in (uid, None):
        raise HTTPException(404, "run not found")
    return r


def get(run_id: str, uid: str):
    r = owned(run_id, uid)
    if r["status"] == "done" and r["result"] is not None:
        return {"run_id": run_id, "status": "done", "idea_id": r["idea_id"], "type": r["type"], "result": r["result"]}
    try:
        return clients.orch("GET", f"/runs/{run_id}", timeout=10)
    except HTTPException:
        return {"run_id": run_id, "status": r["status"], "idea_id": r["idea_id"], "type": r["type"]}


def answer(run_id: str, uid: str, text: str):
    r = owned(run_id, uid)
    out = clients.orch("POST", f"/runs/{run_id}/answer", {"answer": text})
    if r["idea_id"]:
        with db() as c:
            runs_repo.append_turn(c, r["idea_id"], {"role": "user", "text": text, "run_id": run_id})
    return out


def approve(run_id: str, uid: str, decision: str, action: str):
    owned(run_id, uid)
    with db() as c:
        runs_repo.add_approval(c, run_id, action, decision)
    return clients.orch("POST", f"/runs/{run_id}/approve", {"decision": decision, "action": action})


async def stream(run_id: str):
    """Pass the orchestrator's SSE bytes straight through (approval_required/question included)."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=5)) as c:
            async with c.stream("GET", f"{url('ORCHESTRATOR_URL')}/runs/{run_id}/events") as r:
                if r.status_code >= 400:
                    yield f"data: {json.dumps({'type': 'error', 'detail': f'orchestrator {r.status_code}'})}\n\n".encode()
                    return
                async for chunk in r.aiter_raw():
                    yield chunk
    except httpx.HTTPError as e:
        yield f"data: {json.dumps({'type': 'error', 'detail': 'stream lost: ' + e.__class__.__name__})}\n\n".encode()
