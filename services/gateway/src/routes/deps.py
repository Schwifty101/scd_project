from fastapi import Depends, Header, HTTPException, Request

from ..services import auth, cache
from ..services.state import RATE_LIMITED


def current_user(authorization: str = Header(default="")) -> str:
    uid = auth.parse_token(authorization.removeprefix("Bearer ").strip()) if authorization else None
    if not uid:
        raise HTTPException(401, "missing or invalid token")
    return uid


def rate_limit(request: Request, authorization: str = Header(default="")):
    uid = auth.parse_token(authorization.removeprefix("Bearer ").strip()) if authorization else None
    ident = f"u:{uid}" if uid else f"ip:{request.client.host if request.client else '?'}"
    if not cache.allow(ident):
        RATE_LIMITED.inc()
        raise HTTPException(429, "rate limit exceeded", headers={"Retry-After": "60"})


User = Depends(current_user)
