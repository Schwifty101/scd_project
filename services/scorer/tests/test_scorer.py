import json

import pytest
from fastapi.testclient import TestClient

from src import backends, main

c = TestClient(main.app)
EV = [{"evidence_id": "a#c1", "card_id": "a", "quote": "I hate X, so slow", "source": "reddit", "url": "u1", "kind": "complaint"},
      {"evidence_id": "b#c1", "card_id": "b", "quote": "Tool Y exists", "source": "hackernews", "url": "u2", "kind": "product"}]
RUB = {"dimension": "demand_pain", "version": "v2", "anchors": {"0": "none", "5": "great"}}


def body(**kw):
    return {"rubric": RUB, "dimension": "demand_pain", "idea": "an app", "evidence": EV,
            "features": {"complaint_count": 1, "n_platforms": 2}, **kw}


@pytest.fixture(autouse=True)
def stub(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "stub")
    monkeypatch.delenv("MODEL_PATH", raising=False)


def test_stub_deterministic_and_cited():
    a, b = c.post("/score", json=body()).json(), c.post("/score", json=body()).json()
    assert a == b and not a["abstained"] and a["rubric_version"] == "v2"
    assert set(a["evidence_ids"]) <= {"a#c1", "b#c1"} and a["model"].startswith("hosted")


def test_no_evidence_abstains():
    r = c.post("/score", json=body(evidence=[])).json()
    assert r["abstained"] and r["confidence"] == 0


def test_local_used_and_unknown_ids_dropped(monkeypatch, tmp_path):
    p = tmp_path / "m.gguf"; p.write_text("x")
    monkeypatch.setenv("MODEL_PATH", str(p))
    monkeypatch.setattr(backends, "local_generate", lambda m: json.dumps(
        {"score": 4, "confidence": .8, "evidence_ids": ["a#c1", "zzz"], "reason": "r"}))
    r = c.post("/score", json=body()).json()
    assert r["model"] == "scorer-lora@v1" and r["evidence_ids"] == ["a#c1"] and r["score"] == 4


def test_local_only_unknown_ids_abstains(monkeypatch, tmp_path):
    p = tmp_path / "m.gguf"; p.write_text("x")
    monkeypatch.setenv("MODEL_PATH", str(p))
    monkeypatch.setattr(backends, "local_generate", lambda m: '{"score":4,"confidence":0.8,"evidence_ids":["nope"]}')
    assert c.post("/score", json=body()).json()["abstained"]


def test_invalid_json_retry_then_fallback(monkeypatch, tmp_path):
    p = tmp_path / "m.gguf"; p.write_text("x")
    monkeypatch.setenv("MODEL_PATH", str(p))
    calls = []
    monkeypatch.setattr(backends, "local_generate", lambda m: calls.append(1) or "not json")
    before = c.get("/fallbacks").json()["total"]
    r = c.post("/score", json=body()).json()
    assert len(calls) == 2 and r["model"].startswith("hosted") and not r["abstained"]
    assert c.get("/fallbacks").json()["total"] == before + 2


def test_local_missing_dep_falls_back(monkeypatch, tmp_path):
    p = tmp_path / "m.gguf"; p.write_text("x")
    monkeypatch.setenv("MODEL_PATH", str(p))  # llama_cpp not installed -> ImportError
    r = c.post("/score", json=body()).json()
    assert r["model"].startswith("hosted") and "local_unavailable" in str(c.get("/fallbacks").json())


def test_out_of_range_output_rejected(monkeypatch, tmp_path):
    p = tmp_path / "m.gguf"; p.write_text("x")
    monkeypatch.setenv("MODEL_PATH", str(p))
    monkeypatch.setattr(backends, "local_generate", lambda m: '{"score":9,"confidence":0.8,"evidence_ids":["a#c1"]}')
    assert c.post("/score", json=body()).json()["model"].startswith("hosted")


def test_prompt_format():
    m = main.build_messages(main.ScoreRequest(**body()))
    assert m[0]["content"] == "Score the idea on demand_pain using rubric demand_pain@v2. Reply with JSON only."
    assert "[a#c1] I hate X" in m[1]["content"]


def test_health_metrics():
    assert c.get("/health").status_code == 200 and c.get("/ready").status_code == 200
    assert b"scorer_requests_total" in c.get("/metrics").content


def test_lenient_confidence_and_hosted_retry(monkeypatch):
    import json

    from src import main as m
    from src.main import ModelOut
    assert ModelOut(score="3.5", confidence="moderate").confidence == 0.6
    assert ModelOut(score=3, confidence="80%").confidence == 0.8
    assert ModelOut(score=3, confidence=85).confidence == 0.85
    for bad in ("banana",):
        try:
            ModelOut(score=3, confidence=bad)
            raise AssertionError("should reject")
        except Exception as e:  # noqa: BLE001
            assert "confidence" in str(e)
    replies = iter(["not json at all", json.dumps({"score": 4, "confidence": "high", "evidence_ids": ["e1"], "reason": "ok"})])
    seen = []
    monkeypatch.setattr(m.llm, "complete", lambda s, u, **k: seen.append(u) or next(replies))
    from idea_common.schemas import Evidence, ScoreRequest
    req = ScoreRequest(rubric="r", dimension="demand_pain", idea="x",
                       evidence=[Evidence(evidence_id="e1", card_id="c", quote="q", source="hackernews", url="u")])
    out = m._hosted(req)
    assert out.score == 4 and out.confidence == 0.85
    assert len(seen) == 2 and "PREVIOUS REPLY WAS INVALID" in seen[1] and "PREVIOUS REPLY" not in seen[0]
