import json

import pytest
from fastapi.testclient import TestClient

from src import budget, drift, replay


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "t"))
    monkeypatch.setenv("RESULTS_DIR", str(tmp_path / "res"))
    monkeypatch.setenv("REPO_ROOT", str(tmp_path))
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "scorer@v2.md").write_text("hi")
    (tmp_path / "rubrics").mkdir()
    (tmp_path / "rubrics" / "registry.yaml").write_text("rubrics_version: r1\n")
    import importlib

    from src import main, registry
    importlib.reload(registry)
    importlib.reload(main)
    return TestClient(main.app)


def rec(i, **kw):
    return {"run_id": "r1", "step_id": i, "agent": "a", "kind": "tool_call", **kw}


def test_trace_flow_and_metrics(client):
    for r in [rec(1, tool="fetch", latency_ms=100, cost_usd=0.01, cache_hit=True),
              rec(2, agent="scorer", kind="llm_call", error="fallback to hosted", cost_usd=0.02, tokens_in=10),
              rec(3, kind="decision", tool="approval", output={"decision": "approve"}),
              rec(4, kind="decision", tool="rail_block"),
              rec(5, agent="verdict", kind="decision", tool="verdict", output={"verdict": "GO"})]:
        assert client.post("/trace", json=r).status_code == 200
    assert len(client.get("/runs/r1/trace").json()) == 5
    c = client.get("/runs/r1/cost").json()
    assert c["cost_usd"] == pytest.approx(0.03) and c["steps"] == 5
    assert client.get("/runs").json()[0]["status"] == "done"
    m = client.get("/metrics").text
    for s in ["cost_per_verdict 0.030000", "fallbacks_total 1", 'approvals_total{decision="approve"} 1',
              "blocked_injections_total 1", "cache_hit_rate 0.5", 'latency_ms_count{agent="a"}']:
        assert s in m
    assert client.get("/runs/nope/trace").status_code == 404
    assert "AgenticOps" in client.get("/dashboard").text


def test_registry_snapshot(client):
    items = {i["name"]: i for i in client.get("/registry").json()}
    assert items["prompts/scorer@v2.md"]["version"] == "v2" and len(items["prompts/scorer@v2.md"]["sha256"]) == 64
    assert items["rubrics/registry.yaml"]["version"] == "r1"
    assert client.post("/registry/snapshot").json()["path"].endswith(".json")


def test_drift(client):
    assert "error" in client.get("/drift").json()
    client.post("/drift/snapshot", json={"kb_stats": {"freshness_days": 2, "coverage_by_niche": {"ai": 100, "fin": 50}},
                                         "verdict_distribution": {"GO": 10, "NO-GO": 10}})
    client.post("/drift/snapshot", json={"kb_stats": {"freshness_days": 45, "coverage_by_niche": {"ai": 100, "fin": 10}},
                                         "verdict_distribution": {"GO": 2, "NO-GO": 18}})
    rep = client.get("/drift").json()
    assert rep["verdict_shift"]["tvd"] == pytest.approx(0.4)
    text = " ".join(rep["alerts"])
    assert "stale" in text and "fin" in text and "TVD" in text


def test_budget():
    t = budget.totals([{"tokens_in": 5, "tokens_out": 5, "cost_usd": 0.5, "kind": "tool_call", "tool": "fetch"}] * 3)
    assert t == {"tokens": 30, "pages": 3, "steps": 3, "cost_usd": 1.5}
    r = budget.check(t, {"steps": 5, "cost_usd": 1.0})
    assert not r["ok"] and r["exceeded"] == ["cost_usd"] and r["remaining"]["steps"] == 2
    assert budget.check(t, {})["ok"]


def test_replay(tmp_path):
    scores = [{"dimension": "demand_pain", "score": 4, "confidence": 0.8, "evidence_ids": ["c1#c0"]}]
    gates = {"n_sources": 3, "n_platforms": 2, "effort_hours": 100}
    prof = {"hours_per_week": 10}
    recs = [{"run_id": "x", "kind": "tool_call", "agent": "validators", "tool": "validate",
             "input": {"profile": prof}, "output": {"scores": scores, "gates": gates}},
            {"run_id": "x", "kind": "decision", "agent": "verdict", "tool": "verdict",
             "output": {"verdict": "GO", "score": 80}}]
    d = tmp_path / "tr"
    d.mkdir()
    (d / "x.jsonl").write_text("\n".join(json.dumps(r) for r in recs))
    seen = {}

    def fake(req):
        seen.update(req)
        return {"verdict": "GO", "score": 80}
    out = replay.replay(replay.load("x", str(d)), fake)
    assert out["match"] and seen["scores"] == scores and seen["gates"] == gates
    out = replay.replay(recs, lambda r: {"verdict": "PIVOT", "score": 60})
    assert not out["match"] and out["diff"]["verdict"] == {"recorded": "GO", "replayed": "PIVOT"}
