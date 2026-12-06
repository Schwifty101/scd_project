"""Verdict cache (Redis) + per-user/IP rate limit."""
import hashlib
import json
import logging
import os
import time

import httpx
from idea_common.svc import url

from .state import get_redis

log = logging.getLogger("gateway")
PROFILE_FIELDS = ["skills", "hours_per_week", "weeks_available", "team_size", "compute", "goal", "interests"]
TTL = 86400
_ver = (0.0, "")


def versions() -> str:
    """rubric+config versions from verdict /config, memoised 60s; safe fallback 'unknown'."""
    global _ver
    if time.time() - _ver[0] < 60:
        return _ver[1]
    try:
        r = httpx.get(f"{url('VERDICT_URL')}/config", timeout=3)
        r.raise_for_status()
        d = r.json()
        # hash the WHOLE config (weights, thresholds, versions): tuning a number must invalidate cached verdicts too
        v = d.get("versions", {}).get("engine", "?") + ":" + hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:16]
    except (httpx.HTTPError, ValueError) as e:
        log.warning("verdict /config unavailable, cache version=unknown: %s", e)
        return "unknown"  # not memoised: retry next call
    _ver = (time.time(), v)
    return v


def key(kind: str, text: str, profile: dict) -> str:
    p = {f: profile.get(f) for f in PROFILE_FIELDS}
    for f in ("skills", "interests"):
        p[f] = sorted(s.lower() for s in p[f] or [])
    raw = json.dumps({"k": kind, "t": " ".join(text.lower().split()), "p": p, "v": versions()}, sort_keys=True)
    return "verdict:" + hashlib.sha256(raw.encode()).hexdigest()


def get(k: str):
    """-> {"result":..., "orch_run":...} or None. Entries in any older shape are treated as misses."""
    try:
        v = get_redis().get(k)
        d = json.loads(v) if v else None
        return d if isinstance(d, dict) and "result" in d and "orch_run" in d else None
    except Exception as e:  # cache is best effort
        log.warning("redis get failed: %s", e)


def put(k: str, result: dict, orch_run: str):
    """Remember the orchestrator run that produced `result`: what-if/challenge on a replayed hit need that run's state."""
    try:
        get_redis().set(k, json.dumps({"result": result, "orch_run": orch_run}), ex=TTL)
    except Exception as e:
        log.warning("redis set failed: %s", e)


def remember_orch(run_id: str, orch_run: str):
    try:
        get_redis().set(f"orch:{run_id}", orch_run, ex=TTL)
    except Exception as e:
        log.warning("redis set failed: %s", e)


def orch_run(run_id: str) -> str:
    """Replayed cache hits have gateway-made run ids ('c-...'); map back to the orchestrator run that made the result."""
    try:
        return get_redis().get(f"orch:{run_id}") or run_id
    except Exception:
        return run_id


def cacheable(result: dict, verdict: dict | None) -> bool:
    """Never cache a degraded run (a service was down/declined/failed): it would be replayed as if it were the truth."""
    scores = (verdict or {}).get("scores") or []
    return not result.get("degraded") and not any(str(s.get("reason", "")).startswith(("scorer error", "scorer failed")) for s in scores)


def remember_run(run_id: str, k: str):
    try:
        get_redis().set(f"runkey:{run_id}", k, ex=TTL)
    except Exception as e:
        log.warning("redis set failed: %s", e)


def key_of_run(run_id: str):
    try:
        return get_redis().get(f"runkey:{run_id}")
    except Exception:
        return None


def allow(ident: str) -> bool:
    """Fixed-window counter per minute. Redis down -> allow."""
    limit = int(os.getenv("RATE_LIMIT", "60"))
    try:
        r = get_redis()
        k = f"rl:{ident}:{int(time.time() // 60)}"
        n = r.incr(k)
        if n == 1:
            r.expire(k, 70)
        return n <= limit
    except Exception as e:
        log.warning("rate limit check failed open: %s", e)
        return True
