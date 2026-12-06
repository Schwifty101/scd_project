from fastapi import APIRouter, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
import json

from ..schemas import AnswerIn, ApproveIn, DiscoverIn, ValidateIn
from ..services import runs
from .deps import User

router = APIRouter()


@router.post("/discover")
def discover(b: DiscoverIn, response: Response, uid: str = User):
    body, hdr = runs.start(uid, "discover", b.niche, b.budget_usd)
    response.headers["X-Cache"] = hdr
    return body


@router.post("/validate")
def validate(b: ValidateIn, response: Response, uid: str = User):
    body, hdr = runs.start(uid, "validate", b.idea, b.budget_usd)
    response.headers["X-Cache"] = hdr
    return body


@router.get("/runs/{run_id}")
def get_run(run_id: str, uid: str = User):
    return runs.get(run_id, uid)


@router.get("/runs/{run_id}/events")
async def events(run_id: str, uid: str = User):
    r = await run_in_threadpool(runs.owned, run_id, uid)
    if r["status"] == "done" and r["result"] is not None:  # finished (or cache replay): orchestrator may not remember it
        async def done():
            yield f"data: {json.dumps({'type': 'result', 'agent': 'gateway', 'detail': r['result'], 'spend_usd': 0})}\n\n".encode()
        gen = done()
    else:
        gen = runs.stream(run_id)
    return StreamingResponse(gen, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/runs/{run_id}/answer")
def answer(run_id: str, b: AnswerIn, uid: str = User):
    return runs.answer(run_id, uid, b.answer)


@router.post("/runs/{run_id}/approve")
def approve(run_id: str, b: ApproveIn, uid: str = User):
    return runs.approve(run_id, uid, b.decision, b.action)
