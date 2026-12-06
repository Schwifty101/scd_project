from fastapi import HTTPException
from idea_common.schemas import Evidence, Profile
from idea_common.svc import make_app
from pydantic import BaseModel, Field

from . import pipeline
from .clients import Upstream

app = make_app("ideation")


class IdeasReq(BaseModel):
    run_id: str = ""
    profile: Profile = Profile()
    niche: str | None = None
    rounds: int = Field(3, ge=1, le=3)


class SkepticReq(BaseModel):
    run_id: str = ""
    idea: dict
    evidence: list[Evidence] = []


@app.post("/ideas")
def ideas(req: IdeasReq):
    try:
        return pipeline.run_ideas(req.run_id, req.profile, req.niche, req.rounds)
    except Upstream as e:
        raise HTTPException(502, str(e))


@app.post("/skeptic")
def skeptic(req: SkepticReq):
    return {"objections": pipeline.skeptic(pipeline.Ctx(req.run_id), req.idea, req.evidence)}
