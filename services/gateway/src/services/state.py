"""Process-wide Redis handle + prometheus counters (tests swap in fakeredis via set_redis)."""
import os

import redis
from prometheus_client import Counter

CACHE_HITS = Counter("cache_hits", "verdict cache hits")  # exposed as cache_hits_total
CACHE_MISSES = Counter("cache_misses", "verdict cache misses")
RATE_LIMITED = Counter("rate_limited", "requests rejected with 429")
RUNS_STARTED = Counter("runs_started", "runs sent to orchestrator", ["type"])
RAIL_BLOCKED = Counter("input_rail_blocked", "inputs rejected by critic rail")

_r = None


def get_redis():
    global _r
    if _r is None:
        _r = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379/0"), decode_responses=True)
    return _r


def set_redis(r):
    global _r
    _r = r
