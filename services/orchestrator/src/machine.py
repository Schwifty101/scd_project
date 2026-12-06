"""M3 orchestrator core: explicit state machines (validate / discover), budgets, retries. No FastAPI here.

All I/O goes through an injected `Clients` object (see clients.py) so tests use fakes.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from idea_common.svc import repo_root
import os
import time
import uuid
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

import yaml
from idea_common import llm
from idea_common.schemas import Profile
from idea_common.trace import emit


# ---------------------------------------------------------------- config / pure helpers
@dataclass
class Config:
    max_usd: float = 2.0
    default_usd: float = 0.5
    max_tokens: int = 400_000
    max_steps: int = 60
    max_pages: int = 100
    approval_timeout_s: float = 120
    answer_timeout_s: float = 120
    call_timeout_s: float = 60
    slow_call_timeout_s: float = 420  # LLM-backed steps (a real model takes minutes, not seconds)
    slow_steps: list = field(default_factory=lambda: ["ideas", "validate", "skeptic", "challenge"])
    retries: int = 2
    backoff_s: float = 0.5
    backoff_factor: float = 2.0
    concurrency: int = 3
    max_ideas: int = 5
    max_objections: int = 3
    min_evidence: int = 3
    deep_k: int = 24
    rubric_version: str = "r1"
    costs: dict = field(default_factory=lambda: {"validate": 0.05, "deep_evidence_search": 0.2, "skeptic": 0.02, "ideas": 0.05})
    expensive: list = field(default_factory=lambda: ["deep_evidence_search"])


def load_config(path: str | None = None) -> Config:
    here = Path(__file__).resolve()
    for p in [path, os.getenv("BUDGETS_CONFIG"), here.parents[1] / "config/budgets.yaml", repo_root(__file__) / "config/budgets.yaml"]:
        if p and Path(p).exists():
            raw = yaml.safe_load(Path(p).read_text()) or {}
            names = {f.name for f in fields(Config)}
            return Config(**{k: v for k, v in raw.items() if k in names})
    return Config()


def needs_approval(spent: float, next_cost: float, cap: float) -> bool:
    """True when running the next step would push spend over the cap."""
    return spent + next_cost > cap + 1e-9


def run_cap(cfg: Config, requested: float | None) -> float:
    """Request budget can only lower the default; never above max_usd."""
    return min(requested, cfg.max_usd) if requested else min(cfg.default_usd, cfg.max_usd)


def h(*parts: Any) -> str:
    return hashlib.sha256("|".join(json.dumps(p, sort_keys=True, default=str) for p in parts).encode()).hexdigest()[:16]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def trace(run_id: str, agent: str, **kw) -> None:
    """Trace without blocking the loop when agentops is configured (emit does a sync POST)."""
    if not os.getenv("AGENTOPS_URL"):
        emit(run_id, agent, **kw)
        return
    try:
        asyncio.get_running_loop().run_in_executor(None, lambda: emit(run_id, agent, **kw))
    except RuntimeError:
        emit(run_id, agent, **kw)


# ---------------------------------------------------------------- states
class S(str, Enum):
    PENDING = "PENDING"
    INTAKE = "INTAKE"
    EVIDENCE = "EVIDENCE"
    SCORING = "SCORING"
    VERDICT = "VERDICT"
    CHALLENGE = "CHALLENGE"
    STABILITY = "STABILITY"
    CARD = "CARD"
    NICHES = "NICHES"
    IDEATION = "IDEATION"
    VALIDATING = "VALIDATING"
    RANKING = "RANKING"
    DONE = "DONE"
    ERROR = "ERROR"
    PARTIAL = "PARTIAL"


FLOWS = {
    "validate": [S.PENDING, S.INTAKE, S.EVIDENCE, S.SCORING, S.VERDICT, S.CHALLENGE, S.STABILITY, S.CARD, S.DONE],
    "discover": [S.PENDING, S.INTAKE, S.NICHES, S.IDEATION, S.VALIDATING, S.RANKING, S.DONE],
}
TERMINAL = {S.DONE, S.ERROR, S.PARTIAL}
# state -> allowed next states. Strictly the next step in the flow, or a terminal (error/partial) from anywhere.
TRANSITIONS = {t: {f[i]: ({f[i + 1]} if i + 1 < len(f) else set()) | {S.ERROR, S.PARTIAL} for i in range(len(f))}
               for t, f in FLOWS.items()}


class Stop(Exception):
    """Budget stop: hard cap, or an approval declined/timed out on a critical step -> partial result."""


class RunError(Exception):
    """Critical failure -> status error."""


class StepFailed(RunError):
    pass


class Declined(Exception):
    """Approval declined for a non-critical step."""


# ---------------------------------------------------------------- Run
@dataclass
class Run:
    type: str
    idea: str = ""
    niche: str = ""
    profile: dict = field(default_factory=dict)
    idea_id: str = ""
    user_id: str = ""
    version: int = 1
    cap_usd: float = 0.5
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = "pending"  # pending|running|waiting_answer|waiting_approval|done|partial|error
    state: str = S.PENDING.value
    events: list = field(default_factory=list)
    result: Any = None
    error: str = ""
    spend: float = 0.0
    reserved: float = 0.0
    tokens: int = 0
    steps: int = 0
    pages: int = 0
    cache_hits: int = 0
    asked: bool = False
    limited: bool = False
    degraded: list = field(default_factory=list)
    data: dict = field(default_factory=dict)      # scores/gates/req kept for /challenge
    partial: dict = field(default_factory=dict)
    finished: bool = False
    _answers: asyncio.Queue = field(default_factory=asyncio.Queue, repr=False)
    _approvals: asyncio.Queue = field(default_factory=asyncio.Queue, repr=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    _hook: Any = field(default=None, repr=False)

    def emit(self, type: str, agent: str, detail: Any = None) -> dict:
        ev = {"type": type, "agent": agent, "detail": detail, "spend_usd": round(self.spend, 6), "ts": now()}
        self.events.append(ev)
        if self._hook:
            self._hook(self)
        return ev

    def goto(self, new: S) -> None:
        cur = S(self.state)
        if new not in TRANSITIONS[self.type].get(cur, set()):
            raise RuntimeError(f"illegal transition {cur.value} -> {new.value} ({self.type})")
        self.state = new.value
        trace(self.id, "orchestrator", kind="decision", input={"from": cur.value}, output={"to": new.value})
        self.emit("state", "orchestrator", {"from": cur.value, "to": new.value})

    def spend_dict(self) -> dict:
        return {"usd": round(self.spend, 6), "cap_usd": self.cap_usd, "tokens": self.tokens, "steps": self.steps,
                "pages": self.pages, "cache_hits": self.cache_hits}

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self) if not f.name.startswith("_")}

    @classmethod
    def from_dict(cls, d: dict) -> "Run":
        names = {f.name for f in fields(cls) if not f.name.startswith("_")}
        return cls(**{k: v for k, v in d.items() if k in names})

    def public(self) -> dict:
        return {"run_id": self.id, "type": self.type, "status": self.status, "state": self.state, "idea_id": self.idea_id,
                "version": self.version, "result": self.result, "error": self.error, "spend": self.spend_dict(),
                "events": len(self.events)}


# ---------------------------------------------------------------- store (memory + optional redis)
class Store:
    # ponytail: sync redis client; fine at this volume, move to redis.asyncio if it shows up in latency
    def __init__(self, redis_url: str | None = None):
        self.runs: dict[str, Run] = {}
        self.cache: dict[str, Any] = {}
        self.r = None
        if redis_url:
            import redis
            self.r = redis.Redis.from_url(redis_url, socket_timeout=2)

    def save(self, run: Run) -> None:
        self.runs[run.id] = run
        if self.r:
            try:
                self.r.set(f"run:{run.id}", json.dumps(run.to_dict(), default=str))
            except Exception:  # noqa: BLE001  # best effort, memory copy is authoritative
                pass

    def get(self, run_id: str) -> Run | None:
        run = self.runs.get(run_id)
        if run or not self.r:
            return run
        try:
            raw = self.r.get(f"run:{run_id}")
            if raw:
                run = Run.from_dict(json.loads(raw))
                run.finished = run.status in ("done", "partial", "error")  # live waiters can't be restored
                return run
        except Exception:  # noqa: BLE001
            pass
        return None

    def cget(self, key: str):
        if key in self.cache:
            return self.cache[key]
        if self.r:
            try:
                raw = self.r.get(f"cache:{key}")
                return json.loads(raw) if raw else None
            except Exception:  # noqa: BLE001
                return None
        return None

    def cset(self, key: str, val: Any) -> None:
        self.cache[key] = val
        if self.r:
            try:
                self.r.set(f"cache:{key}", json.dumps(val, default=str), ex=7 * 86400)
            except Exception:  # noqa: BLE001
                pass

    def ping(self) -> bool:
        if not self.r:
            return True
        try:
            return bool(self.r.ping())
        except Exception:  # noqa: BLE001
            return False


# ---------------------------------------------------------------- engine
DIMS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
VERDICT_ORDER = {"GO": 0, "PIVOT": 1, "NO-GO": 2, "INSUFFICIENT_EVIDENCE": 3, "INSUFFICIENT": 3}
REWRITE_SYS = "Rewrite the startup idea to apply the requested change. Keep it to 2-3 sentences. Output only the idea."


def short_reason(card: dict) -> str:
    v = card.get("verdict") or {}
    fails = [f"{k}: {r}" for k, r in (v.get("gate_reasons") or {}).items() if (v.get("gates") or {}).get(k) == "fail"]
    if fails:
        return "; ".join(fails)[:200]
    weak = v.get("weakest_dimension")
    return f"{v.get('verdict', '?')} (score {v.get('score', 0)}), weakest: {weak}" if weak else f"{v.get('verdict', '?')} (score {v.get('score', 0)})"


class Engine:
    def __init__(self, clients, cfg: Config | None = None, store: Store | None = None):
        self.c = clients
        self.cfg = cfg or Config()
        self.store = store or Store()

    # ---- run lifecycle
    def new_run(self, type: str, idea: str = "", niche: str = "", profile: dict | None = None, idea_id: str = "",
                user_id: str = "", budget_usd: float | None = None, version: int = 1) -> Run:
        prof = Profile(**(profile or {}))
        run = Run(type=type, idea=idea, niche=niche, profile=prof.model_dump(), idea_id=idea_id or "", user_id=user_id or "",
                  version=version, cap_usd=run_cap(self.cfg, budget_usd))
        run._hook = self.store.save
        self.store.save(run)
        return run

    async def execute(self, run: Run) -> Run:
        run.status = "running"
        try:
            result = await (self.validate_idea(run, run.idea) if run.type == "validate" else self.discover(run))
            run.goto(S.DONE)
            run.status, run.result = "done", result
        except Stop as e:
            run.status, run.error = "partial", str(e)
            run.state = S.PARTIAL.value
            run.result = {**run.partial, "partial": True, "reason": str(e), "spend": run.spend_dict()}
        except RunError as e:
            run.status, run.error, run.state = "error", str(e), S.ERROR.value
        except Exception as e:  # noqa: BLE001
            run.status, run.error, run.state = "error", f"internal error: {e}", S.ERROR.value
        trace(run.id, "orchestrator", kind="decision", input={"final": run.status}, output={"error": run.error})
        if run.status == "error":
            run.emit("error", "orchestrator", {"message": run.error, "fatal": True})
        else:
            await self.publish(run)
            run.emit("result", "orchestrator", {"status": run.status, "result": run.result})
        run.finished = True
        self.store.save(run)
        return run

    async def publish(self, run: Run) -> None:
        payload = {"run_id": run.id, "idea_id": run.idea_id, "version": run.version, "type": run.type, "result": run.result}
        try:
            await self._attempt(run, "gateway_result", lambda: self.c.gateway_result(run.id, payload))
        except StepFailed as e:
            run.degraded.append("gateway_result")
            run.emit("error", "gateway", {"degraded": True, "message": str(e)})

    # ---- guarded calls
    async def _attempt(self, run: Run, name: str, fn):
        """Per-call timeout + bounded retries with backoff. Raises StepFailed."""
        cfg, last = self.cfg, None
        limit = cfg.slow_call_timeout_s if name in cfg.slow_steps else cfg.call_timeout_s
        for i in range(cfg.retries + 1):
            try:
                return await asyncio.wait_for(fn(), limit)
            except Exception as e:  # noqa: BLE001  (incl. TimeoutError)
                last = e
                trace(run.id, "orchestrator", kind="decision", input={"step": name, "attempt": i + 1}, error=repr(e))
                if isinstance(e, asyncio.TimeoutError) and name in cfg.slow_steps:
                    break  # retrying re-launches the whole expensive step; fail instead of tripling the load
                if i < cfg.retries:
                    run.emit("tool", name, {"retry": i + 1, "error": repr(e)})
                    await asyncio.sleep(cfg.backoff_s * cfg.backoff_factor ** i)
        raise StepFailed(f"{name} failed after {i + 1} attempt(s): {last!r}")

    async def approval(self, run: Run, action: str, cost: float) -> bool:
        run.emit("approval_required", "orchestrator", {"action": action, "cost_usd": cost, "spent_usd": round(run.spend, 6),
                                                       "cap_usd": run.cap_usd})
        run.status = "waiting_approval"
        try:
            decision = await asyncio.wait_for(run._approvals.get(), self.cfg.approval_timeout_s)
        except asyncio.TimeoutError:
            decision = "decline"
            run.emit("tool", "orchestrator", {"approval_timeout": action})
        run.status = "running"
        ok = decision == "approve"
        trace(run.id, "orchestrator", kind="decision", input={"approval": action, "cost_usd": cost}, output={"approved": ok})
        return ok

    async def call(self, run: Run, name: str, fn, *, critical: bool = True, expensive: bool | None = None,
                   agent: str | None = None):
        cfg = self.cfg
        est = float(cfg.costs.get(name, 0.0))
        expensive = name in cfg.expensive if expensive is None else expensive
        async with run._lock:  # serialises approvals + reservations across concurrent idea validations
            if run.steps >= cfg.max_steps:
                raise Stop(f"max_steps ({cfg.max_steps}) reached")
            if run.tokens >= cfg.max_tokens or run.pages >= cfg.max_pages:
                raise Stop("token/page budget reached")
            if expensive or needs_approval(run.spend + run.reserved, est, run.cap_usd):
                if not await self.approval(run, name, est):
                    if critical:
                        raise Stop(f"{name} declined: budget cap ${run.cap_usd:.2f}")
                    raise Declined(name)
            run.steps += 1
            run.reserved += est
        try:
            res = await self._attempt(run, name, fn)
        finally:
            run.reserved -= est
        cost = res.get("cost_usd") if isinstance(res, dict) else None
        run.spend += float(cost) if isinstance(cost, (int, float)) else est
        if isinstance(res, dict):
            run.tokens += int(res.get("tokens", 0) or 0)
            run.pages += int(res.get("pages", 0) or 0)
        run.emit("tool", agent or name, {"tool": name})
        return res

    async def soft(self, run: Run, name: str, fn, default, **kw):
        """Non-critical step: failure or declined approval degrades (error event) instead of ending the run."""
        try:
            return await self.call(run, name, fn, critical=False, **kw)
        except (StepFailed, Declined) as e:
            run.degraded.append(name)
            run.emit("error", name, {"degraded": True, "message": str(e) or f"{name} declined"})
            return default

    # ---- validate workflow (Figure 3)
    async def _validators(self, run: Run, text: str, answer: str, evidence: list | None, track: bool = True) -> dict:
        ih = h(text, answer, run.profile, [e.get("evidence_id") for e in evidence or []])
        rv = self.cfg.rubric_version
        meta = self.store.cget(f"{ih}:_meta:{rv}")
        scores = [self.store.cget(f"{ih}:{d}:{rv}") for d in DIMS]
        if meta is not None and all(scores):
            run.cache_hits += 1
            trace(run.id, "orchestrator", kind="decision", input={"cache": "hit", "idea_hash": ih})
            run.emit("tool", "validators", {"tool": "validate", "cache": "hit"})
            return {**meta, "scores": scores}
        text_in = f"{text}\n\nClarifications: {answer}" if answer else text
        res = await self.call(run, "validate", lambda: self.c.validate(run.id, text_in, run.profile, evidence), agent="validators")
        by_dim = {s.get("dimension"): s for s in res.get("scores", [])}
        if all(d in by_dim for d in DIMS):  # only cache complete score sets
            for d in DIMS:
                self.store.cset(f"{ih}:{d}:{rv}", by_dim[d])
            self.store.cset(f"{ih}:_meta:{rv}", {k: v for k, v in res.items() if k != "scores"})
        return res

    async def validate_idea(self, run: Run, text: str, *, track: bool = True, intake: bool = True) -> dict:
        cfg = self.cfg

        def go(s: S):
            if track:
                run.goto(s)
            else:
                run.emit("agent", "validate", {"idea": text[:60], "stage": s.value})

        go(S.INTAKE)
        if intake:
            r = await self.call(run, "rail", lambda: self.c.rail(run.id, text), agent="critic")
            if not r.get("ok", True):
                raise RunError(f"idea rejected by input rail: {r.get('reason', '')}")

        go(S.EVIDENCE)
        answer = ""
        ev = await self._validators(run, text, answer, None)
        qs = ev.get("clarifying_questions") or []
        if qs and track and not run.asked:  # discover children never block on user questions
            run.asked = True
            run.emit("question", "validators", {"questions": qs})
            run.status = "waiting_answer"
            try:
                answer = str(await asyncio.wait_for(run._answers.get(), cfg.answer_timeout_s))
            except asyncio.TimeoutError:
                run.emit("error", "validators", {"degraded": True, "message": "no answer, continuing with assumptions"})
            run.status = "running"
            if answer:
                ev = await self._validators(run, text, answer, None)
        evidence = ev.get("evidence") or []
        if ev.get("missing") or len(evidence) < cfg.min_evidence:  # expensive: deeper retrieval, needs approval
            found = await self.soft(run, "deep_evidence_search", lambda: self.c.kb_search(run.id, text, cfg.deep_k), None, agent="kb")
            if found is None:
                run.limited = True
                run.emit("agent", "validators", {"evidence": "limited"})
            else:
                items = found.get("items") or []
                run.pages += len(items)
                if items:
                    ev = await self._validators(run, text, answer, items)
                    evidence = ev.get("evidence") or items

        go(S.SCORING)
        scores, gates = ev.get("scores") or [], ev.get("gates") or {}
        run.partial = {"idea": text, "scores": scores, "evidence": evidence, "evidence_limited": run.limited}
        for s in scores:
            run.emit("agent", f"scorer:{s.get('dimension')}", {"score": s.get("score"), "confidence": s.get("confidence")})

        go(S.VERDICT)
        req = {"idea_id": run.idea_id, "version": run.version, "run_id": run.id, "profile": run.profile, "scores": scores,
               "gates": gates, "objections": []}
        verdict = await self.call(run, "verdict", lambda: self.c.verdict(run.id, req), agent="verdict")
        run.partial["verdict"] = verdict

        go(S.CHALLENGE)
        sk = await self.soft(run, "skeptic", lambda: self.c.skeptic(run.id, text, evidence), {}, agent="ideation")
        objs = (sk.get("objections") or [])[: cfg.max_objections]
        accepted: list[dict] = []
        if objs:
            claims = [{"claim": o.get("claim", ""), "evidence_ids": o.get("evidence_ids", [])} for o in objs]
            chk = await self.soft(run, "check", lambda: self.c.check(run.id, claims), {}, agent="critic")
            for o, r in zip(objs, chk.get("results") or []):
                o["accepted"] = bool(r.get("supported"))
                if o["accepted"]:
                    accepted.append({"dimension": o.get("dimension"), "claim": o.get("claim")})
        if accepted:
            req2 = {**req, "objections": accepted}
            v2 = await self.soft(run, "verdict", lambda: self.c.verdict(run.id, req2), None, agent="verdict")
            if v2:
                verdict, req = v2, req2

        go(S.STABILITY)
        wi = await self.soft(run, "whatif", lambda: self.c.whatif(run.id, req), {}, agent="verdict")

        go(S.CARD)
        card = {"verdict": verdict, "evidence": evidence, "objections": objs, "whatif": wi.get("options", []),
                "evidence_limited": run.limited, "degraded": list(run.degraded), "spend": run.spend_dict()}
        if track:
            run.data = {"req": req, "idea": text}
        return card

    # ---- discover workflow (Figure 2)
    async def discover(self, run: Run) -> dict:
        cfg = self.cfg
        run.goto(S.INTAKE)
        if run.niche:
            r = await self.call(run, "rail", lambda: self.c.rail(run.id, run.niche), agent="critic")
            if not r.get("ok", True):
                raise RunError(f"niche rejected by input rail: {r.get('reason', '')}")

        run.goto(S.NICHES)
        nv = await self.soft(run, "niches", lambda: self.c.niches(run.id), [], agent="analyst")
        niches = nv.get("niches", []) if isinstance(nv, dict) else nv
        niche = run.niche
        if not niche and niches:
            top = max(niches, key=lambda n: (n.get("label") == "rising", n.get("trend_slope", 0)))
            niche = top.get("name") or top.get("id") or ""
        run.emit("agent", "analyst", {"niche": niche, "candidates": len(niches)})

        run.goto(S.IDEATION)
        res = await self.call(run, "ideas", lambda: self.c.ideas(run.id, run.profile, niche, 3), agent="ideation")
        ideas = [i for i in res.get("ideas", []) if not i.get("dropped")][: cfg.max_ideas]

        run.goto(S.VALIDATING)
        sem = asyncio.Semaphore(cfg.concurrency)

        async def one(i: dict):
            async with sem:
                return await self.validate_idea(run, f"{i.get('title', '')}: {i.get('pitch', '')}", track=False, intake=False)

        outs = await asyncio.gather(*[one(i) for i in ideas], return_exceptions=True)
        ranked, stop = [], None
        for i, o in zip(ideas, outs):
            if isinstance(o, Stop):
                stop = stop or o
            elif isinstance(o, BaseException):
                run.degraded.append(f"validate:{i.get('title')}")
                run.emit("error", "validate", {"degraded": True, "idea": i.get("title"), "message": str(o)})
            else:
                ranked.append({"title": i.get("title"), "pitch": i.get("pitch"), "verdict": o, "reason": short_reason(o)})

        run.goto(S.RANKING) if not stop else None
        ranked.sort(key=lambda r: (VERDICT_ORDER.get(r["verdict"]["verdict"].get("verdict"), 9), -float(r["verdict"]["verdict"].get("score", 0))))
        result = {"niche": niche, "ideas": ranked, "spend": run.spend_dict()}
        if stop:
            run.partial = result
            raise stop
        return result

    # ---- what-if / challenge
    async def whatif(self, idea_id: str, version: int, change: dict, run_id: str | None = None,
                     base_result: dict | None = None) -> Run:
        base = self.store.get(run_id) if run_id else None
        text = change.get("idea_text") or (base.idea if base else "") or (base_result or {}).get("idea", "")
        if not text:
            raise ValueError("no idea text: give change.idea_text or a known run_id")
        hint = change.get("hint") or change.get("dimension") or "narrower scope"
        stub = f"{text} (Narrowed scope: {hint}.)"
        user = f"Idea: {text}\nChange dimension: {change.get('dimension', '')}\nRequested change: {hint}"
        try:
            new_text = (await asyncio.to_thread(llm.complete, REWRITE_SYS, user, run_id=run_id or "", agent="whatif", stub=stub)).strip() or stub
        except Exception:  # noqa: BLE001  # rewrite is best-effort; fall back to deterministic clause
            new_text = stub
        run = self.new_run("validate", new_text, profile=base.profile if base else None, idea_id=idea_id or (base.idea_id if base else ""),
                           user_id=base.user_id if base else "", budget_usd=base.cap_usd if base else None, version=version + 1)
        toks = (len(REWRITE_SYS) + len(user) + len(new_text)) // 4
        run.tokens += toks
        run.spend += toks * llm.price()["out"]
        run.emit("llm", "whatif", {"rewrite": new_text, "tokens": toks})
        return await self.execute(run)

    async def challenge(self, run_id: str, claim: str, evidence_ids: list[str], dimension: str) -> dict:
        run = self.store.get(run_id)
        if not run or "req" not in run.data:
            raise KeyError(run_id)
        r = await self.call(run, "challenge", lambda: self.c.challenge(run_id, claim, evidence_ids), agent="critic")
        critic = {"verdict": r.get("verdict"), "reason": r.get("reason", "")}
        trace(run_id, "orchestrator", kind="decision", input={"challenge": claim, "dimension": dimension}, output=critic)
        cur = run.result["verdict"]
        if critic["verdict"] != "removed":
            return {"critic": critic, "verdict": cur}
        req = {**run.data["req"], "objections": run.data["req"].get("objections", []) + [{"dimension": dimension, "claim": claim}]}
        new = await self.call(run, "verdict", lambda: self.c.verdict(run_id, req), agent="verdict")
        run.data["req"] = req
        run.result = {**run.result, "verdict": new}
        run.emit("result", "orchestrator", {"challenge": claim, "verdict": new.get("verdict"), "score": new.get("score")})
        await self.publish(run)
        self.store.save(run)
        return {"critic": critic, "verdict": new, "new_verdict": new}  # gateway persists `new_verdict`
