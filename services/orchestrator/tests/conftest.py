import asyncio

import pytest

from src.machine import DIMS, Config, Engine, Store


def score(d, s=4.0):
    return {"dimension": d, "score": s, "confidence": 0.8, "evidence_ids": ["c1#c0"], "rubric_version": "r1"}


class Fake:
    """Injectable Clients. `fail[name]` = number of times to raise before succeeding (inf = always)."""

    def __init__(self, **kw):
        self.calls, self.fail = [], {}
        self.questions, self.evidence, self.missing = [], [{"evidence_id": "c1#c0"}] * 3, []
        self.objections, self.supported, self.verdicts = [], True, ["GO"]
        self.challenge_result = "removed"
        self.__dict__.update(kw)

    async def _hit(self, name, *a):
        self.calls.append(name)
        n = self.fail.get(name, 0)
        if n:
            self.fail[name] = n - 1
            raise RuntimeError(f"{name} boom")

    async def rail(self, run_id, text):
        await self._hit("rail"); return {"ok": "BAD" not in text, "reason": "injection"}

    async def validate(self, run_id, idea, profile, evidence=None):
        await self._hit("validate")
        qs = self.questions if "Clarifications" not in idea else []
        return {"scores": [score(d) for d in DIMS], "gates": {"n_sources": 3}, "evidence": evidence or self.evidence,
                "missing": self.missing if not evidence else [], "clarifying_questions": qs}

    async def kb_search(self, run_id, query, k=8):
        await self._hit("kb_search"); return {"items": [{"evidence_id": f"x{i}#c0"} for i in range(4)]}

    async def niches(self, run_id):
        await self._hit("niches"); return [{"name": "pets", "label": "flat", "trend_slope": 1}, {"name": "ai", "label": "rising", "trend_slope": 2}]

    async def ideas(self, run_id, profile, niche, rounds=3):
        await self._hit("ideas")
        return {"ideas": [{"title": t, "pitch": f"pitch {t}"} for t in ("a", "b", "c")], "dropped": []}

    async def skeptic(self, run_id, idea, evidence):
        await self._hit("skeptic"); return {"objections": self.objections}

    async def check(self, run_id, claims):
        await self._hit("check"); return {"results": [{"supported": self.supported} for _ in claims]}

    async def verdict(self, run_id, req):
        await self._hit("verdict")
        n = len(req["objections"])
        v = self.verdicts[0]
        title_v = self.by_idea(req) if hasattr(self, "by_idea") else v
        return {"verdict": title_v, "score": 80 - 20 * n, "confidence": 0.8, "scores": req["scores"], "weakest_dimension": "risk"}

    async def whatif(self, run_id, req):
        await self._hit("whatif"); return {"options": [{"change": "x"}]}

    async def challenge(self, run_id, claim, evidence_ids):
        await self._hit("challenge"); return {"verdict": self.challenge_result, "reason": "r"}

    async def score(self, run_id, req):
        return {}

    async def gateway_result(self, run_id, payload):
        await self._hit("gateway"); self.published = payload


def mk(fake=None, **cfg):
    base = dict(backoff_s=0, approval_timeout_s=0.3, answer_timeout_s=0.3, call_timeout_s=1, retries=2, default_usd=1.0)
    base.update(cfg)
    f = fake or Fake()
    return Engine(f, Config(**base), Store()), f


def run_(engine, **kw):
    r = engine.new_run(kw.pop("type", "validate"), kw.pop("idea", "an app"), **kw)
    return r


def states(run):
    return [e["detail"]["to"] for e in run.events if e["type"] == "state"]


async def wait_status(run, status, t=2):
    for _ in range(int(t / 0.01)):
        if run.status == status:
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"status {run.status} != {status}")
