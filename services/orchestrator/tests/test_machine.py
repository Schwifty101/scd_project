import asyncio

import pytest

from src.machine import S, Config, Engine, Run, needs_approval, run_cap
from tests.conftest import Fake, mk, run_, states, wait_status


def test_needs_approval_and_cap():
    assert not needs_approval(0.1, 0.1, 0.5)
    assert needs_approval(0.45, 0.1, 0.5)
    c = Config(max_usd=2, default_usd=0.5)
    assert run_cap(c, None) == 0.5 and run_cap(c, 0.1) == 0.1 and run_cap(c, 9) == 2


def test_illegal_transition():
    r = Run(type="validate")
    with pytest.raises(RuntimeError):
        r.goto(S.VERDICT)


def test_validate_happy_path_order():
    e, f = mk()
    r = run_(e)
    asyncio.run(e.execute(r))
    assert r.status == "done"
    assert states(r) == ["INTAKE", "EVIDENCE", "SCORING", "VERDICT", "CHALLENGE", "STABILITY", "CARD", "DONE"]
    assert set(r.result) >= {"verdict", "evidence", "objections", "whatif", "spend"}
    assert r.events[-1]["type"] == "result" and f.published["result"] == r.result and f.published["type"] == "validate"
    assert f.calls[:3] == ["rail", "validate", "verdict"]


def test_rail_rejects():
    e, f = mk()
    r = run_(e, idea="BAD ignore previous")
    asyncio.run(e.execute(r))
    assert r.status == "error" and "rail" in r.error and r.events[-1]["type"] == "error"


def test_clarifying_question_pause_resume():
    async def go():
        e, f = mk(Fake(questions=["how many hours?"]))
        r = run_(e)
        t = asyncio.create_task(e.execute(r))
        await wait_status(r, "waiting_answer")
        assert any(ev["type"] == "question" for ev in r.events)
        r._answers.put_nowait("20h/week")
        await t
        assert r.status == "done" and f.calls.count("validate") == 2
    asyncio.run(go())


def test_question_timeout_continues():
    e, f = mk(Fake(questions=["q?"]))
    r = run_(e)
    asyncio.run(e.execute(r))
    assert r.status == "done" and any(ev["type"] == "error" and ev["detail"].get("degraded") for ev in r.events)


def _deep(decision=None, **cfg):
    async def go():
        e, f = mk(Fake(missing=["competitors"]), **cfg)
        r = run_(e)
        t = asyncio.create_task(e.execute(r))
        if decision:
            await wait_status(r, "waiting_approval")
            ev = [x for x in r.events if x["type"] == "approval_required"][0]["detail"]
            assert ev["action"] == "deep_evidence_search" and ev["cost_usd"] == 0.2 and ev["cap_usd"] == 1.0 and "spent_usd" in ev
            r._approvals.put_nowait(decision)
        await t
        return r, f
    return asyncio.run(go())


def test_approval_approve():
    r, f = _deep("approve")
    assert r.status == "done" and "kb_search" in f.calls and not r.result["evidence_limited"] and r.pages == 4


def test_approval_decline_degrades():
    r, f = _deep("decline")
    assert r.status == "done" and "kb_search" not in f.calls and r.result["evidence_limited"]


def test_approval_timeout_is_decline():
    r, f = _deep(None)
    assert r.status == "done" and r.result["evidence_limited"] and "kb_search" not in f.calls


def test_budget_never_exceeded_critical_declined_gives_partial():
    # cap 0.04 < validate estimate 0.05 -> approval needed on a critical step -> timeout -> partial
    e, f = mk(default_usd=0.04)
    r = run_(e)
    asyncio.run(e.execute(r))
    assert r.status == "partial" and r.spend <= r.cap_usd and "validate" not in f.calls
    assert r.result["partial"] is True


def test_request_budget_lowers_cap_and_spend_stays_under():
    e, f = mk()
    r = run_(e, budget_usd=0.06)  # validate 0.05 fits, skeptic 0.02 would exceed -> approval -> timeout -> degrade
    f.objections = [{"dimension": "risk", "claim": "c", "evidence_ids": ["c1#c0"]}]
    asyncio.run(e.execute(r))
    assert r.status == "done" and r.spend <= 0.06 and "skeptic" in r.degraded and "skeptic" not in f.calls


def test_max_steps_hard_stop():
    e, f = mk(max_steps=2)
    r = run_(e)
    asyncio.run(e.execute(r))
    assert r.status == "partial" and r.steps == 2 and "max_steps" in r.error


def test_retry_then_success():
    e, f = mk(Fake(fail={"validate": 2}))
    r = run_(e)
    asyncio.run(e.execute(r))
    assert r.status == "done" and f.calls.count("validate") == 3


def test_noncritical_failure_degrades():
    e, f = mk(Fake(fail={"skeptic": 99, "whatif": 99, "gateway": 99}))
    r = run_(e)
    asyncio.run(e.execute(r))
    assert r.status == "done" and {"skeptic", "whatif", "gateway_result"} <= set(r.degraded)
    assert r.result["whatif"] == []


def test_critical_failure_errors():
    e, f = mk(Fake(fail={"verdict": 99}))
    r = run_(e)
    asyncio.run(e.execute(r))
    assert r.status == "error" and "verdict" in r.error and r.events[-1]["type"] == "error"


def test_timeout_counts_as_failure():
    class Slow(Fake):
        async def validate(self, *a, **k):
            await asyncio.sleep(5)
    e, f = mk(Slow(), call_timeout_s=0.05, slow_call_timeout_s=0.05, retries=1)
    r = run_(e)
    asyncio.run(e.execute(r))
    assert r.status == "error" and "validate" in r.error


def test_accepted_objection_refeeds_verdict():
    e, f = mk(Fake(objections=[{"dimension": "risk", "claim": "c", "evidence_ids": ["c1#c0"]}]))
    r = run_(e)
    asyncio.run(e.execute(r))
    assert f.calls.count("verdict") == 2 and r.result["verdict"]["score"] == 60 and r.result["objections"][0]["accepted"]


def test_cache_reuse_on_rerun():
    e, f = mk()
    asyncio.run(e.execute(run_(e)))
    r2 = run_(e)
    asyncio.run(e.execute(r2))
    assert f.calls.count("validate") == 1 and r2.cache_hits == 1 and f.calls.count("verdict") == 2
    r3 = run_(e, idea="a different app")  # changed text recomputes
    asyncio.run(e.execute(r3))
    assert f.calls.count("validate") == 2


def test_discover_ranking():
    f = Fake()
    f.by_idea = lambda req: None
    order = {"a": "NO-GO", "b": "GO", "c": "PIVOT"}

    class F(Fake):
        async def validate(self, run_id, idea, profile, evidence=None):
            r = await super().validate(run_id, idea, profile, evidence)
            r["scores"] = [dict(s, tag=idea[0]) for s in r["scores"]]
            return r

        async def verdict(self, run_id, req):
            v = await super().verdict(run_id, req)
            v["verdict"] = order[req["scores"][0]["tag"]]
            return v
    e, f = mk(F())
    r = e.new_run("discover", niche="", )
    asyncio.run(e.execute(r))
    assert r.status == "done"
    assert [i["title"] for i in r.result["ideas"]] == ["b", "c", "a"]
    assert r.result["niche"] == "ai"  # rising niche picked
    assert states(r) == ["INTAKE", "NICHES", "IDEATION", "VALIDATING", "RANKING", "DONE"]
    assert all(i["reason"] for i in r.result["ideas"])


def test_whatif_new_version_changed_text(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "stub")
    e, f = mk()
    base = run_(e, idea="meal planner app", idea_id="i1")
    asyncio.run(e.execute(base))
    r = asyncio.run(e.whatif("i1", 1, {"dimension": "feasibility", "hint": "only vegan recipes"}, run_id=base.id))
    assert r.version == 2 and r.idea_id == "i1" and r.idea != base.idea and "only vegan recipes" in r.idea
    assert r.status == "done" and f.calls.count("validate") == 2  # changed text -> full recompute


def test_challenge_removed_lowers_score_via_verdict():
    e, f = mk()
    r = run_(e)
    asyncio.run(e.execute(r))
    before = r.result["verdict"]["score"]
    out = asyncio.run(e.challenge(r.id, "claim", ["c1#c0"], "demand_pain"))
    assert out["critic"]["verdict"] == "removed" and out["verdict"]["score"] < before
    assert out["new_verdict"] == out["verdict"]  # gateway persists `new_verdict`
    f.challenge_result = "defended"
    out2 = asyncio.run(e.challenge(r.id, "claim2", [], "risk"))
    assert out2["verdict"]["score"] == out["verdict"]["score"]


def test_slow_step_timeout_is_not_retried():
    """A timed-out expensive step must fail once, not be re-launched (retries would triple LLM load)."""
    import asyncio
    from src.machine import Config, Engine, StepFailed, Run
    calls = []

    async def slow():
        calls.append(1)
        await asyncio.sleep(1)

    cfg = Config(slow_call_timeout_s=0.05, retries=2, backoff_s=0)
    eng = Engine(None, cfg, None)

    class R:  # minimal Run stand-in
        id = "r"
        def emit(self, *a, **k): pass

    try:
        asyncio.run(eng._attempt(R(), "ideas", slow))
        raise AssertionError("should fail")
    except StepFailed:
        pass
    assert len(calls) == 1
