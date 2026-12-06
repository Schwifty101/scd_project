"""FastAPI shell over machine.Engine."""
from __future__ import annotations

import asyncio
import json
import os
from typing import Literal, Optional

from fastapi import HTTPException
from idea_common.svc import make_app
from pydantic import BaseModel

from .clients import HttpClients
from .machine import Engine, Stop, Store, load_config

engine = Engine(HttpClients(), load_config(), Store(os.getenv("REDIS_URL")))
_tasks: set = set()
app = make_app("orchestrator", ready=lambda: engine.store.ping())  # redis optional: ping() is True without it


class RunIn(BaseModel):
    type: Literal["validate", "discover"]
    idea: str = ""
    niche: str = ""
    profile: dict = {}
    idea_id: Optional[str] = None
    user_id: Optional[str] = None
    budget_usd: Optional[float] = None


class AnswerIn(BaseModel):
    answer: str


class ApproveIn(BaseModel):
    decision: Literal["approve", "decline"]


class WhatIfIn(BaseModel):
    idea_id: str = ""
    version: int = 1
    run_id: Optional[str] = None
    change: dict
    base_result: Optional[dict] = None


class ChallengeIn(BaseModel):
    run_id: str
    claim: str
    evidence_ids: list[str] = []
    dimension: str


def _run(run_id: str):
    run = engine.store.get(run_id)
    if not run:
        raise HTTPException(404, "unknown run")
    return run


@app.post("/runs")
async def create_run(body: RunIn):
    if body.type == "validate" and not body.idea.strip():
        raise HTTPException(422, "idea required for validate")
    run = engine.new_run(body.type, body.idea, body.niche, body.profile, body.idea_id or "", body.user_id or "", body.budget_usd)
    t = asyncio.create_task(engine.execute(run))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return {"run_id": run.id}


@app.get("/runs/{run_id}")
async def get_run(run_id: str):
    return _run(run_id).public()


@app.get("/runs/{run_id}/events")
async def run_events(run_id: str):
    from fastapi.responses import StreamingResponse
    run = _run(run_id)

    async def gen():  # replay from start, then live until the run finishes
        i = 0
        while True:
            done = run.finished  # read before draining so late events are not lost
            while i < len(run.events):
                yield f"data: {json.dumps(run.events[i], default=str)}\n\n"
                i += 1
            if done:
                return
            await asyncio.sleep(0.05)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/runs/{run_id}/answer")
async def answer(run_id: str, body: AnswerIn):
    run = _run(run_id)
    if run.status != "waiting_answer":
        raise HTTPException(409, "run is not waiting for an answer")
    run._answers.put_nowait(body.answer)
    return {"ok": True}


@app.post("/runs/{run_id}/approve")
async def approve(run_id: str, body: ApproveIn):
    run = _run(run_id)
    if run.status != "waiting_approval":
        raise HTTPException(409, "run is not waiting for approval")
    run._approvals.put_nowait(body.decision)
    return {"ok": True}


@app.post("/whatif")
async def whatif(body: WhatIfIn):
    try:
        run = await engine.whatif(body.idea_id, body.version, body.change, body.run_id, body.base_result)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"run_id": run.id, "version": run.version, "status": run.status, "error": run.error, "result": run.result}


@app.post("/challenge")
async def challenge(body: ChallengeIn):
    try:
        return await engine.challenge(body.run_id, body.claim, body.evidence_ids, body.dimension)
    except KeyError:
        raise HTTPException(404, "unknown run or run has no verdict to challenge")
    except Stop as e:
        raise HTTPException(409, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))
