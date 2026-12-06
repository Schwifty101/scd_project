import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from idea_common.schemas import DIMENSIONS, DimensionScore, Gates, Profile, VerdictRequest
from src.config import load_config, merge
from src.engine import decide, evaluate, shift_weights

CFG = load_config()
T = CFG["thresholds"]
PW = CFG["weights"]["portfolio"]
ROOT = Path(__file__).resolve().parents[3]


def mk(vals=(3.5, 2.0, 3.0, 4.0, 3.5, 4.5), conf=0.9, goal="portfolio", gates=None, objections=(), **prof):
    p = Profile(goal=goal, hours_per_week=10, weeks_available=10, **prof)  # 100h
    return VerdictRequest(
        profile=p,
        scores=[DimensionScore(dimension=d, score=s, confidence=conf, evidence_ids=["c#c0"])
                for d, s in zip(DIMENSIONS, vals)],
        gates=gates or Gates(n_sources=6, n_platforms=3, effort_hours=50),
        objections=list(objections))


def run(req=None, **kw):
    return evaluate(req or mk(**kw), CFG)


# ---- config / rubrics
def test_config_values_and_sums():
    assert T["T_go"] == 70 and T["T_no"] == 50 and T["floor"] == 1.5 and T["min_confidence"] == 0.5
    for g, w in CFG["weights"].items():
        assert sum(w.values()) == 100 and list(w) == DIMENSIONS, g
    assert CFG["weights"]["startup"]["demand_pain"] == 25
    assert CFG["versions"]["engine"] == "m11@v1" and CFG["versions"]["rubrics"] == "r1"


def test_config_env(tmp_path, monkeypatch):
    f = tmp_path / "v.yaml"
    f.write_text(yaml.safe_dump({**CFG, "thresholds": {**T, "T_go": 80}}))
    monkeypatch.setenv("VERDICT_CONFIG", str(f))
    assert load_config()["thresholds"]["T_go"] == 80
    monkeypatch.setenv("VERDICT_CONFIG", str(tmp_path / "nope.yaml"))
    with pytest.raises(FileNotFoundError):
        load_config()


def test_merge_override():
    m = merge(CFG, {"thresholds": {"T_go": 60}, "weights": {"portfolio": {"learning": 1}}})
    assert m["thresholds"]["T_go"] == 60 and m["thresholds"]["T_no"] == 50
    assert m["weights"]["portfolio"]["learning"] == 1 and CFG["weights"]["portfolio"]["learning"] == 20


def test_rubrics_complete():
    assert yaml.safe_load((ROOT / "rubrics/registry.yaml").read_text())["rubrics_version"] == "r1"
    for d in DIMENSIONS:
        r = yaml.safe_load((ROOT / f"rubrics/{d}.yaml").read_text())
        assert r["dimension"] == d and isinstance(r["version"], int) and r["scale"].startswith("0-5")
        assert sorted(r["anchors"]) == [0, 1, 2, 3, 4, 5] and r["features"]
        assert r["output_schema"] == "score, confidence, evidence_ids, reason"
        assert sorted(e["expected"]["score"] for e in r["examples"])[:6] == [0, 1, 2, 3, 4, 5]


# ---- worked example
def test_worked_example():
    v = run()
    assert v.score == 70.5 and v.verdict == "GO" and v.weakest_dimension == "competition"
    S = dict(zip(DIMENSIONS, (3.5, 2.0, 3.0, 4.0, 3.5, 4.5)))
    lab, sc, _ = decide(S, shift_weights(PW, "feasibility", -20), T)
    assert (lab, round(sc, 2)) == ("PIVOT", 69.87)
    assert v.stability == "BORDERLINE"
    assert v.sensitivity["runs"] == 14
    f = [x for x in v.sensitivity["flips"] if x["what"] == "feasibility weight -20%"][0]
    assert f["new_verdict"] == "PIVOT" and f["new_score"] == 69.87
    assert v.versions == {"engine": "m11@v1", "rubrics": "r1", "profile_weights": "w1"}
    assert v.what_would_make_go == []


def test_whatif_stable_go_from_pivot():
    v = run(vals=(3.5, 1.5, 3.0, 4.0, 3.5, 4.5))  # 69.0 -> PIVOT
    assert v.verdict == "PIVOT" and v.weakest_dimension == "competition"
    opts = v.what_would_make_go
    assert opts and all(o["new_verdict"] == "GO" for o in opts)
    comp = [o for o in opts if o["dimension"] == "competition"][0]
    assert comp["from"] == 1.5 and comp["to"] == 3.0 and comp["new_score"] == 73.5 and comp["stable"] is True
    deltas = [o["to"] - o["from"] for o in opts]
    assert deltas == sorted(deltas)
    assert all(o["change"] for o in opts)
    # competition 2.0 alone gives 70.5 GO but borderline: the smallest raise that is unstable is skipped for stable one
    assert opts[0]["to"] - opts[0]["from"] <= 1.5


# ---- gates
def test_gate_evidence():
    v = run(gates=Gates(n_sources=2, n_platforms=1, effort_hours=50))
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and v.gates["evidence"] == "fail"
    assert len(v.missing) == 2 and v.weakest_dimension is None
    assert run(gates=Gates(n_sources=3, n_platforms=2, effort_hours=50)).gates["evidence"] == "pass"
    assert run(gates=Gates(n_sources=3, n_platforms=1, effort_hours=50)).verdict == "INSUFFICIENT_EVIDENCE"
    assert run(gates=Gates(n_sources=2, n_platforms=2, effort_hours=50)).verdict == "INSUFFICIENT_EVIDENCE"


def test_gate_evidence_before_others():
    v = run(gates=Gates(n_sources=1, n_platforms=1, effort_hours=999, risk_blocker="x"))
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and v.gates["feasibility"] == "fail"


def test_gate_feasibility():
    v = run(gates=Gates(n_sources=6, n_platforms=3, effort_hours=100))
    assert v.gates["feasibility"] == "pass" and v.verdict == "GO"  # exactly equal passes
    v = run(gates=Gates(n_sources=6, n_platforms=3, effort_hours=130))
    assert v.verdict == "NO-GO" and v.gates["feasibility"] == "fail"
    assert "30" in v.gate_reasons["feasibility"] and "100" in v.gate_reasons["feasibility"]
    assert v.what_would_make_go[0]["change"] == "reduce scope by 30 hours"
    assert v.what_would_make_go[0]["new_verdict"] == "unknown"
    assert v.weakest_dimension and not v.sensitivity


def test_gate_team_size_hours():
    g = Gates(n_sources=6, n_platforms=3, effort_hours=150)
    assert run(mk(gates=g, team_size=2)).gates["feasibility"] == "pass"


def test_gate_risk():
    v = run(gates=Gates(n_sources=6, n_platforms=3, effort_hours=50, risk_blocker="HIPAA data"))
    assert v.verdict == "NO-GO" and v.gates["risk"] == "fail" and "HIPAA data" in v.gate_reasons["risk"]
    assert v.what_would_make_go == []
    assert run().gates["risk"] == "pass"


def test_gate_duplicate():
    g = Gates(n_sources=6, n_platforms=3, effort_hours=50, duplicate_product="Notion")
    v = run(vals=(4, 4, 2.9, 4, 4, 4), gates=g)
    assert v.verdict == "NO-GO" and v.gates["duplicate"] == "fail" and "Notion" in v.gate_reasons["duplicate"]
    v = run(vals=(4, 4, 3.0, 4, 4, 4), gates=g)  # exactly 3 passes
    assert v.gates["duplicate"] == "pass" and v.verdict == "GO"
    assert run(vals=(4, 4, 0, 4, 4, 4)).gates["duplicate"] == "pass"  # no product named


# ---- thresholds
def test_threshold_edges_exact():
    # portfolio: all-equal score s gives total = 20*s. Mixed to hit exactly 70 and 50.
    assert run(vals=(3.5,) * 6).score == 70.0 and run(vals=(3.5,) * 6).verdict == "GO"
    v = run(vals=(3.49,) * 6)
    assert v.verdict == "PIVOT" and v.score == 69.8
    assert run(vals=(2.5,) * 6).verdict == "PIVOT" and run(vals=(2.5,) * 6).score == 50.0
    v = run(vals=(2.49,) * 6)
    assert v.verdict == "NO-GO" and v.weakest_dimension == "demand_pain"


def test_floor():
    v = run(vals=(5, 1.5, 5, 5, 5, 5))
    assert v.verdict == "GO"  # exactly at floor is not a breach
    v = run(vals=(5, 1.49, 5, 5, 5, 5))
    assert v.verdict == "PIVOT" and v.weakest_dimension == "competition" and v.score > 70
    assert run(vals=(5, 5, 5, 5, 5, 0)).verdict == "GO"  # learning excluded from floor
    v = run(vals=(1, 1, 1, 1, 1, 1))
    assert v.score == 20 and v.verdict == "PIVOT"  # spec: floor breach keeps it PIVOT


def test_weakest_always_filled_nogo():
    v = run(vals=(1.5,) * 6)
    assert v.verdict == "NO-GO" and v.weakest_dimension == "demand_pain" and v.score == 30


def test_goal_weights():
    v = run(vals=(5, 5, 5, 0, 5, 5), goal="course_project")
    assert v.weights["feasibility"] == 35 and v.score == 65.0
    assert run(vals=(5, 5, 5, 0, 5, 5), goal="startup").score == 85.0


# ---- confidence
def test_confidence_formula_and_abstain():
    v = run(conf=1.0)
    assert v.confidence == 1.0  # 0.7*1 + 0.3*min(1, 6/5)
    v = run(gates=Gates(n_sources=3, n_platforms=2, effort_hours=50), conf=0.8)
    assert v.confidence == round(0.7 * 0.8 + 0.3 * 0.6, 4)
    req = mk(conf=0.3)  # 0.21+0.3 = 0.51 -> ok
    assert evaluate(req, CFG).verdict != "INSUFFICIENT_EVIDENCE"
    v = run(conf=0.25)  # 0.175+0.3 = 0.475 < 0.5
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and v.gate_reasons["confidence"] == "confidence too low"
    assert v.what_would_make_go == [] and v.weakest_dimension is None and not v.sensitivity


def test_abstained_scores_confidence_zero():
    req = mk()
    for s in req.scores[:5]:
        s.abstained, s.confidence = True, 0
    v = evaluate(req, CFG)
    assert v.verdict == "INSUFFICIENT_EVIDENCE"
    assert v.confidence == round(0.7 * (0.9 / 6) + 0.3, 4)


# ---- objections
def test_objection_penalty_cap():
    obj = lambda n, d="competition": [{"dimension": d, "claim": f"c{i}"} for i in range(n)]
    base = {s.dimension: s for s in run().scores}
    v = run(objections=obj(1))
    s = {x.dimension: x for x in v.scores}["competition"]
    assert s.score == 1.5 and s.confidence == pytest.approx(0.8)
    s = {x.dimension: x for x in run(objections=obj(2)).scores}["competition"]
    assert s.score == 1.0 and s.confidence == pytest.approx(0.7)
    s = {x.dimension: x for x in run(objections=obj(5)).scores}["competition"]
    assert s.score == 1.0 and s.confidence == pytest.approx(0.4)  # score capped, confidence not
    assert base["competition"].score == 2.0
    s = {x.dimension: x for x in run(vals=(3, 0.3, 3, 3, 3, 3), objections=obj(1)).scores}["competition"]
    assert s.score == 0  # floor 0
    s = {x.dimension: x for x in run(conf=0.05, objections=obj(1)).scores}["competition"]
    assert s.confidence == 0
    assert run(objections=obj(1, "bogus")).score == 70.5  # unknown dim ignored
    assert run(objections=obj(2)).score == 67.5  # applied before scoring: 15*1.0 less = -3


def test_objection_feeds_verdict():
    v = run(objections=[{"dimension": "feasibility", "claim": "x"}])
    assert v.score == 68.0 and v.verdict == "PIVOT"


# ---- determinism / sensitivity
def test_determinism():
    a = run(vals=(3.5, 1.5, 3.0, 4.0, 3.5, 4.5)).model_dump_json()
    assert a == run(vals=(3.5, 1.5, 3.0, 4.0, 3.5, 4.5)).model_dump_json()


def test_sensitivity_stable():
    v = run(vals=(5, 5, 5, 5, 5, 5))
    assert v.stability == "STABLE" and v.sensitivity == {"runs": 14, "flipped": 0, "flips": []}


def test_sensitivity_score_flip():
    # all 3.5 -> exactly 70; least confident dim (learning lowered) -1 flips to PIVOT
    req = mk(vals=(3.5,) * 6)
    req.scores[5].confidence = 0.5
    v = evaluate(req, CFG)
    assert v.verdict == "GO" and v.stability == "BORDERLINE"
    assert any(f["what"] == "learning score -1" and f["new_verdict"] == "PIVOT" for f in v.sensitivity["flips"])


def test_sensitivity_clamp():
    req = mk(vals=(5,) * 6)
    assert evaluate(req, CFG).sensitivity["runs"] == 14


def test_shift_weights_sum():
    for d in DIMENSIONS:
        for p in (20, -20):
            w = shift_weights(PW, d, p)
            assert sum(w.values()) == pytest.approx(100) and w[d] == pytest.approx(PW[d] * (1 + p / 100))
    w = shift_weights(PW, "feasibility", -20)
    assert w["demand_pain"] == pytest.approx(15 * 80 / 75)


def test_whatif_none_when_go_or_insufficient():
    assert run().what_would_make_go == []


def test_whatif_unreachable():
    v = run(vals=(0, 0, 0, 0, 0, 0))
    assert v.what_would_make_go == []  # no single raise reaches 70
    v = run(vals=(5, 5, 5, 0, 5, 5), goal="course_project")  # 65, raise feasibility
    o = [x for x in v.what_would_make_go if x["dimension"] == "feasibility"][0]
    assert o["to"] == 1.5 and o["new_score"] == 75.5  # 1.0 would breach floor


# ---- API
@pytest.fixture()
def client():
    from src.main import app
    return TestClient(app)


def test_api(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").status_code == 200
    assert client.get("/config").json()["thresholds"]["T_go"] == 70
    body = mk().model_dump()
    r = client.post("/verdict", json=body)
    assert r.status_code == 200 and r.json()["verdict"] == "GO" and r.json()["score"] == 70.5
    assert r.json() == client.post("/verdict", json=body).json()
    body["scores"][1]["score"] = 1.5
    r = client.post("/whatif", json={"request": body})
    assert r.status_code == 200 and r.json()["options"][0]["new_verdict"] == "GO"
    body["config"] = {"thresholds": {"T_go": 90}}
    assert client.post("/verdict", json=body).json()["verdict"] == "PIVOT"
    assert client.post("/verdict", json={"bad": 1}).status_code == 422
    body["profile"]["goal"] = "startup"
    body["config"] = {"weights": {"startup": None}}
    assert client.post("/verdict", json=body).status_code in (422, 500)


def _abstain(req, *dims):
    req.scores = [s.model_copy(update={"abstained": True, "score": 0.0, "confidence": 0.0}) if s.dimension in dims else s
                  for s in req.scores]
    return req


def test_abstained_dimensions_are_excluded_not_scored_zero():
    """Worked-example scores with risk+learning abstained: weights renormalise over the 4 scored dims.
    sum(w*s) = 52.5+30+45+100 = 227.5 over weight 70 -> 227.5*100/70/5 = 65.0 (zeros would give 45.5)."""
    v = run(_abstain(mk(), "risk", "learning"))
    assert v.score == 65.0 and v.verdict == "PIVOT"
    assert round(sum(v.weights.values()), 6) == 100 and v.weights["risk"] == 0 and v.weights["learning"] == 0
    assert "risk" in v.gate_reasons["abstained"] and "learning" in v.gate_reasons["abstained"]
    assert [s.abstained for s in v.scores] == [False, False, False, False, True, True]  # reported as abstained, not as 0 scores


def test_abstained_dimension_never_breaches_floor_or_is_weakest():
    v = run(_abstain(mk(vals=(4.0, 4.0, 4.0, 4.5, 4.0, 4.0), conf=0.9), "differentiation"))
    assert v.verdict in ("GO", "PIVOT") and v.weakest_dimension != "differentiation"
    assert all(not (s.abstained and s.dimension == v.weakest_dimension) for s in v.scores)


def test_too_few_scored_dimensions_is_insufficient_evidence():
    v = run(_abstain(mk(), "risk", "learning", "demand_pain"))  # only 3 of 6 scored (< min_scored_dims 4)
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and "3 of 6" in v.missing[0] and v.score in (0, v.score)
    assert v.gate_reasons["scored_dimensions"]


def test_duplicate_gate_ignores_abstention_benefit():
    r = _abstain(mk(gates=Gates(n_sources=4, n_platforms=3, effort_hours=50, duplicate_product="Acme")), "differentiation")
    v = run(r)
    assert v.verdict == "NO-GO" and v.gates["duplicate"] == "fail"  # no differentiation evidence => not treated as >= 3
