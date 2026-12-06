from fastapi import HTTPException

from ..db import db
from ..repositories import users as repo
from . import auth


def register(email: str, password: str) -> dict:
    with db() as c:
        uid = repo.create(c, email, auth.hash_pw(password))
    if not uid:
        raise HTTPException(409, "email already registered")
    return {"user_id": uid, "token": auth.make_token(uid)}


def login(email: str, password: str) -> dict:
    with db() as c:
        u = repo.by_email(c, email)
    if not u or not auth.check_pw(password, u["hash"]):
        raise HTTPException(401, "invalid email or password")
    return {"user_id": u["id"], "token": auth.make_token(u["id"])}


def get_profile(uid: str) -> dict:
    with db() as c:
        p = repo.get_profile(c, uid)
    if not p:  # defaults mirror idea_common Profile
        return {"user_id": uid, "skills": [], "hours_per_week": 10, "weeks_available": 12, "team_size": 1,
                "compute": "laptop", "goal": "portfolio", "interests": []}
    return p


def save_profile(uid: str, p: dict) -> dict:
    with db() as c:
        repo.save_profile(c, uid, p)
    return get_profile(uid)
