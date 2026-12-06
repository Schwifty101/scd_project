import os
from contextlib import asynccontextmanager

from fastapi import Depends, Response
from fastapi.middleware.cors import CORSMiddleware
from idea_common.svc import make_app
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .db import db, migrate
from .routes import auth, ideas, internal, profile, runs
from .routes.deps import rate_limit
from .services.state import get_redis


def ready() -> bool:
    try:
        with db() as c:
            c.execute("SELECT 1")
        return bool(get_redis().ping())
    except Exception:
        return False


@asynccontextmanager
async def lifespan(_):
    migrate()
    yield


app = make_app("gateway", ready)
app.router.lifespan_context = lifespan
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "*").split(","), allow_methods=["*"],
                   allow_headers=["*"], expose_headers=["X-Cache"])
for r in (auth.router, profile.router, runs.router, ideas.router):
    app.include_router(r, dependencies=[Depends(rate_limit)])
app.include_router(internal.router)


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
