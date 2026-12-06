from functools import lru_cache

from fastapi import HTTPException
from pydantic import BaseModel

from idea_common.schemas import Verdict, VerdictRequest
from idea_common.svc import make_app

from .config import load_config, merge
from .engine import evaluate

app = make_app("verdict", ready=lambda: bool(_cfg()))
_cfg = lru_cache(maxsize=1)(load_config)  # ponytail: config read once; restart pod after ConfigMap change


def _run(req: VerdictRequest) -> Verdict:
    try:
        return evaluate(req, merge(_cfg(), req.config))
    except (KeyError, TypeError) as e:  # unknown goal/dimension in override config
        raise HTTPException(422, f"bad config: {e!r}")


class WhatIf(BaseModel):
    request: VerdictRequest


@app.post("/verdict", response_model=Verdict)
def verdict(req: VerdictRequest):
    return _run(req)


@app.post("/whatif")
def whatif(body: WhatIf):
    return {"options": _run(body.request).what_would_make_go}


@app.get("/config")
def config():
    return _cfg()
