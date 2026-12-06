"""HTTP to analyst/kb/critic with retries + timeouts. 4xx is not retried. Final failure -> Upstream (clear 502)."""
import os
import time

import httpx
from idea_common.svc import url


class Upstream(Exception):
    pass


def call(name: str, method: str, path: str, *, json=None, params=None, retries: int = 2, timeout: float = 10):
    last = ""
    for i in range(retries + 1):
        try:
            r = httpx.request(method, f"{url(name)}{path}", json=json, params=params, timeout=timeout)
            if r.status_code < 500:
                r.raise_for_status()
                return r.json()
            last = f"HTTP {r.status_code}"
        except httpx.HTTPStatusError as e:
            raise Upstream(f"{name} rejected {path}: {e.response.status_code}") from e
        except httpx.TransportError as e:
            last = type(e).__name__
        time.sleep(float(os.getenv("RETRY_SLEEP", "0.3")) * (i + 1))
    raise Upstream(f"{name.removesuffix('_URL').lower()} unavailable ({path}): {last}")
