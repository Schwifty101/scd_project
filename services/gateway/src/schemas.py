"""Pydantic request models (length caps + non-empty at the trust boundary)."""
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

Short = Field(min_length=1, max_length=60)


class Creds(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(min_length=8, max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("invalid email")
        return v


class ProfileIn(BaseModel):
    skills: list[str] = Field(default=[], max_length=30)
    hours_per_week: float = Field(default=10, gt=0, le=168)
    weeks_available: float = Field(default=12, gt=0, le=104)
    team_size: int = Field(default=1, ge=1, le=50)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Literal["startup", "portfolio", "course_project"] = "portfolio"
    interests: list[str] = Field(default=[], max_length=30)

    @field_validator("skills", "interests")
    @classmethod
    def _items(cls, v):
        v = [s.strip() for s in v if s.strip()]
        if any(len(s) > 60 for s in v):
            raise ValueError("item too long")
        return v


def _nonblank(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("must not be empty")
    return v


class ValidateIn(BaseModel):
    idea: str = Field(max_length=4000)
    budget_usd: Optional[float] = Field(default=None, gt=0, le=100)
    _c = field_validator("idea")(_nonblank)


class DiscoverIn(BaseModel):
    niche: str = Field(max_length=300)
    budget_usd: Optional[float] = Field(default=None, gt=0, le=100)
    _c = field_validator("niche")(_nonblank)


class AnswerIn(BaseModel):
    answer: str = Field(max_length=2000)
    _c = field_validator("answer")(_nonblank)


class ApproveIn(BaseModel):
    decision: Literal["approve", "approved", "decline", "declined", "deny", "denied"]
    action: str = Field(default="", max_length=200)


class ChallengeIn(BaseModel):
    claim: str = Field(max_length=1000)
    evidence_ids: list[str] = Field(default=[], max_length=50)
    dimension: str = Field(default="", max_length=40)
    run_id: str = Field(default="", max_length=100)
    _c = field_validator("claim")(_nonblank)


class WhatIfIn(BaseModel):
    change: dict | str
    version: Optional[int] = Field(default=None, ge=1)
    run_id: str = Field(default="", max_length=100)


class InternalResult(BaseModel):
    run_id: str
    idea_id: Optional[str] = None
    version: int = 1
    type: Literal["validate", "discover", "whatif", "challenge"] = "validate"
    result: dict
