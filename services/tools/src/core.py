"""M5 core: the only code allowed to touch the internet. Allow-list, rate limit, robots, cache, back-off, sanitiser, budget."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from collections import Counter, defaultdict
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from pydantic import BaseModel

from . import connectors
from .sanitise import sanitise


class FetchRequest(BaseModel):
    source: str
    query: str = ""
    url: str = ""
    limit: int = 20
    params: dict = {}
    run_id: str = ""


class FetchResponse(BaseModel):
    ok: bool
    items: list[dict] = []
    cached: bool = False
    blocked_reason: str | None = None
    injections_stripped: int = 0
    error: str | None = None


class Blocked(Exception):
    pass


class Tools:
    def __init__(self, cfg: dict, client: httpx.AsyncClient | None = None, backoff_sleep=asyncio.sleep, redis=None):
        self.cfg = cfg
        self.domains: dict = dict(cfg.get("domains", {}))
        if os.getenv("GITHUB_TOKEN") and "api.github.com" in self.domains:  # token => 30 req/min search
            d = dict(self.domains["api.github.com"])
            d["rate_interval_s"] = min(d.get("rate_interval_s", 0), 2.1)
            self.domains["api.github.com"] = d
        self.ua = os.getenv("USER_AGENT") or cfg.get("user_agent", "IdeaValidatorBot/1.0")
        self.ua_token = self.ua.split("/")[0].split()[0]
        self.client = client or httpx.AsyncClient(timeout=cfg.get("timeout_s", 20), headers={"User-Agent": self.ua})
        self.backoff_sleep = backoff_sleep
        self.redis = redis if redis is not None else self._redis()
        self.ttl = cfg.get("cache_ttl_s", 3600)
        self.max_pages = cfg.get("max_pages_per_run", 60)
        self.mem: dict[str, tuple[float, dict]] = {}
        self.blob: dict = {}  # big shared payloads (yc list); ponytail: memory only
        self.robots: dict[str, RobotFileParser] = {}
        self.locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.next_ok: dict[str, float] = {}
        self.pages: Counter = Counter()
        self.stats = {"fetches": 0, "cache_hits": 0, "blocked": 0, "errors": 0, "injections_stripped": 0,
                      "upstream_requests": 0, "per_domain": Counter()}

    @staticmethod
    def _redis():
        if not os.getenv("REDIS_URL"):
            return None
        try:
            import redis
            return redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=1)
        except Exception:  # noqa: BLE001
            return None

    # ---- cache ----
    def _cget(self, k):
        if self.redis:
            try:
                v = self.redis.get("tools:" + k)
                if v:
                    return json.loads(v)
            except Exception:  # noqa: BLE001
                pass
        e = self.mem.get(k)
        return e[1] if e and e[0] > time.monotonic() else None

    def _cset(self, k, v):
        self.mem[k] = (time.monotonic() + self.ttl, v)
        if self.redis:
            try:
                self.redis.setex("tools:" + k, self.ttl, json.dumps(v))
            except Exception:  # noqa: BLE001
                pass

    # ---- guarded http ----
    async def _throttle(self, host: str):
        async with self.locks[host]:
            wait = self.next_ok.get(host, 0) - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self.next_ok[host] = time.monotonic() + self.domains[host].get("rate_interval_s", 0)

    async def _robots_ok(self, url: str, run_id: str) -> bool:
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        rp = self.robots.get(base)
        if rp is None:
            rp = RobotFileParser()
            r = await self.http(base + "/robots.txt", run_id)
            if r.status_code == 200:
                rp.parse(r.text.splitlines())
            elif r.status_code < 500:
                rp.parse([])  # no robots.txt => allowed
            else:
                rp.parse(["User-agent: *", "Disallow: /"])  # server error => be conservative
            self.robots[base] = rp
        return rp.can_fetch(self.ua_token, url)

    async def http(self, url: str, run_id: str = "", *, method="GET", params=None, headers=None, data=None,
                   json_body=None, robots=False) -> httpx.Response:
        for _ in range(4):  # follow <=3 redirects, re-checking the allow-list each hop
            host = urlparse(url).hostname or ""
            if host not in self.domains:
                raise Blocked(f"domain not allow-listed: {host}")
            if robots and not await self._robots_ok(url, run_id):
                raise Blocked("robots.txt disallows")
            if run_id:
                self.pages[run_id] += 1
                if self.pages[run_id] > self.max_pages:
                    raise Blocked(f"budget exceeded: {self.max_pages} pages per run")
            r = await self._send(host, method, url, params, headers, data, json_body)
            if r.is_redirect and r.headers.get("location"):
                url, params = urljoin(url, r.headers["location"]), None
                continue
            return r
        raise Blocked("too many redirects")

    async def _send(self, host, method, url, params, headers, data, json_body):
        bo = self.cfg.get("backoff", {})
        retries, base, cap = bo.get("retries", 3), bo.get("base_s", 1.0), bo.get("max_s", 20)
        for attempt in range(retries + 1):
            await self._throttle(host)
            self.stats["upstream_requests"] += 1
            self.stats["per_domain"][host] += 1
            r = await self.client.request(method, url, params=params, headers=headers, data=data, json=json_body)
            if (r.status_code == 429 or r.status_code >= 500) and attempt < retries:
                try:
                    wait = float(r.headers.get("retry-after", ""))
                except ValueError:
                    wait = base * 2 ** attempt
                await self.backoff_sleep(min(wait, cap))
                continue
            return r
        return r  # unreachable

    # ---- public ----
    async def fetch(self, req: FetchRequest) -> FetchResponse:
        t0 = time.monotonic()
        self.stats["fetches"] += 1
        key = hashlib.sha1(json.dumps([req.source, req.query, req.url, req.limit, req.params], sort_keys=True).encode()).hexdigest()
        resp, hit = None, False
        cached = self._cget(key)
        if cached:
            self.stats["cache_hits"] += 1
            resp, hit = FetchResponse(**{**cached, "cached": True}), True
        else:
            try:
                fn = connectors.CONNECTORS.get(req.source)
                if fn is None:
                    raise Blocked(f"unknown source: {req.source}")
                items = await fn(self, req)
                n = 0
                for it in items:
                    for f in ("title", "text"):
                        it[f], k = sanitise(it.get(f) or "")
                        n += k
                    it["meta"] = {k2: (sanitise(v)[0] if isinstance(v, str) else v) for k2, v in (it.get("meta") or {}).items()}
                self.stats["injections_stripped"] += n
                resp = FetchResponse(ok=True, items=items, injections_stripped=n)
                self._cset(key, resp.model_dump())
            except Blocked as e:
                self.stats["blocked"] += 1
                resp = FetchResponse(ok=False, blocked_reason=str(e))
            except httpx.TimeoutException:
                self.stats["errors"] += 1
                resp = FetchResponse(ok=False, error="timeout")
            except Exception as e:  # noqa: BLE001  # network/HTTP/parse errors -> ok:false, never raise
                self.stats["errors"] += 1
                resp = FetchResponse(ok=False, error=f"{type(e).__name__}: {e}"[:300])
        await asyncio.to_thread(self._trace, req, resp, hit, int((time.monotonic() - t0) * 1000))
        return resp

    @staticmethod
    def _trace(req, resp, hit, ms):
        try:
            from idea_common import trace
            trace.emit(req.run_id or "adhoc", "tools", "tool_call", tool=req.source,
                       input={"query": req.query, "url": req.url, "limit": req.limit},
                       output={"ok": resp.ok, "n": len(resp.items), "blocked": resp.blocked_reason,
                               "injections_stripped": resp.injections_stripped},
                       latency_ms=ms, cache_hit=hit, error=resp.error)
        except Exception:  # noqa: BLE001
            pass

    def get_stats(self) -> dict:
        return {**self.stats, "per_domain": dict(self.stats["per_domain"]), "pages_by_run": dict(self.pages)}
