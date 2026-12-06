from fastapi import APIRouter, Query

from ..schemas import ChallengeIn, WhatIfIn
from ..services import ideas
from .deps import User

router = APIRouter()


@router.get("/ideas")
def list_ideas(uid: str = User):
    return ideas.list_(uid)


@router.get("/ideas/{iid}/versions")
def versions(iid: str, uid: str = User):
    return ideas.versions(iid, uid)


@router.post("/ideas/{iid}/challenge")
def challenge(iid: str, b: ChallengeIn, uid: str = User):
    return ideas.challenge(iid, uid, b)


@router.post("/ideas/{iid}/whatif")
def whatif(iid: str, b: WhatIfIn, uid: str = User):
    return ideas.whatif(iid, uid, b)


@router.get("/compare")
def compare(a: str = Query(max_length=64), b: str = Query(max_length=64), uid: str = User):
    return ideas.compare(a, b, uid)
