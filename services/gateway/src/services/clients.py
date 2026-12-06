"""Outbound calls: critic rail, verdict config, orchestrator proxy."""
import logging

import httpx
from fastapi import HTTPException
from idea_common.svc import url

from .state import RAIL_BLOCKED

log = logging.getLogger("gateway")


def input_rail(text: str):
    """Fail closed on a critic 'not ok'; fail open (warn) only if the critic is unreachable."""
    try:
        r = httpx.post(f"{url('CRITIC_URL')}/rail", json={"text": text}, timeout=5)
        r.raise_for_status()
        body = r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("critic /rail unreachable, failing open: %s", e)
        return
    if not body.get("ok", True):
        RAIL_BLOCKED.inc()
        raise HTTPException(400, body.get("reason") or "input rejected")


def orch(method: str, path: str, json=None, timeout: float = 60):
    try:
        r = httpx.request(method, f"{url('ORCHESTRATOR_URL')}{path}", json=json, timeout=timeout)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"orchestrator unreachable: {e.__class__.__name__}")
    if r.status_code >= 400:
        raise HTTPException(r.status_code if r.status_code < 500 else 502, f"orchestrator: {r.text[:300]}")
    return r.json()
