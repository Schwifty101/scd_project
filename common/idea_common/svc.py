"""Service discovery + app factory. All URLs come from env (never hard-coded localhost in images)."""
from __future__ import annotations

import os

import httpx
from fastapi import FastAPI

# env var -> default k8s DNS name (namespace-local). Compose sets the same names as service hostnames.
_DEFAULTS = {
    "GATEWAY_URL": "http://gateway:8000", "ORCHESTRATOR_URL": "http://orchestrator:8000",
    "TOOLS_URL": "http://tools:8000", "SCOUTS_URL": "http://scouts:8000", "KB_URL": "http://kb:8000",
    "ANALYST_URL": "http://analyst:8000", "IDEATION_URL": "http://ideation:8000",
    "VALIDATORS_URL": "http://validators:8000", "SCORER_URL": "http://scorer:8000",
    "VERDICT_URL": "http://verdict:8000", "CRITIC_URL": "http://critic:8000",
    "AGENTOPS_URL": "http://agentops:8000",
}


def repo_root(file: str):
    """Nearest ancestor holding config/, rubrics/ or prompts/ (repo checkout or /app in an image); else cwd."""
    from pathlib import Path
    for p in Path(file).resolve().parents:
        if any((p / d).is_dir() for d in ("config", "rubrics", "prompts")):
            return p
    return Path.cwd()


def url(name: str) -> str:
    return os.getenv(name, _DEFAULTS[name]).rstrip("/")


def post(name: str, path: str, json: dict, timeout: float = 60, retries: int = 1):
    """POST with one retry; raises httpx.HTTPError on final failure."""
    last = None
    for _ in range(retries + 1):
        try:
            r = httpx.post(f"{url(name)}{path}", json=json, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as e:
            last = e
    raise last  # type: ignore[misc]


def get(name: str, path: str, timeout: float = 30, **params):
    r = httpx.get(f"{url(name)}{path}", params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()


def make_app(title: str, ready=lambda: True) -> FastAPI:
    """FastAPI with /health and /ready. `ready` returns True when deps reachable."""
    app = FastAPI(title=title)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready_():
        from fastapi import HTTPException
        if not ready():
            raise HTTPException(503, "not ready")
        return {"status": "ready"}

    return app
