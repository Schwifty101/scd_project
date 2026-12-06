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


class MemRedis:
    """REDIS_URL unset -> in-process stand-in for the 5 calls the gateway makes. ponytail: no TTL expiry, single process."""
    def __init__(self):
        self.d = {}

    def ping(self):
        return True

    def get(self, k):
        return self.d.get(k)

    def set(self, k, v, ex=None):
        self.d[k] = v
        return True

    def incr(self, k):
        self.d[k] = int(self.d.get(k, 0)) + 1
        return self.d[k]

    def expire(self, k, s):
        return True


def get_redis():
    global _r
    if _r is None:
        u = os.getenv("REDIS_URL")
        _r = redis.Redis.from_url(u, decode_responses=True) if u else MemRedis()
    return _r


def set_redis(r):
    global _r
    _r = r
