import json

import pytest

import evalcore as ec
import run_eval
import tune


def fake_verdict(req):
    """Stand-in engine: mean score*20 vs thresholds; abstained-everything -> INSUFFICIENT_EVIDENCE."""
    cfg = (req.get("config") or {}).get("thresholds", {})  # real engine nests thresholds
    sc = [s for s in req["scores"] if not s.get("abstained")]
    if not sc:
        return {"verdict": "INSUFFICIENT_EVIDENCE", "score": 0}
    score = sum(s["score"] for s in sc) / len(sc) * 20
    v = "GO" if score >= cfg.get("T_go", 70) else "NO-GO" if score < cfg.get("T_no", 50) else "PIVOT"
    return {"verdict": v, "score": score}


def mk(n=30):
    ideas, rec = [], {}
    for i in range(n):
        s = [4.5, 3.0, 2.0][i % 3]  # 90 / 60 / 40
        label = ["GO", "PIVOT", "NO-GO"][i % 3]
        ideas.append({"id": f"i{i}", "idea": "x", "profile": {}, "human_verdict": label})
        rec[f"i{i}"] = {"id": f"i{i}", "gates": {}, "scores": [{"dimension": "demand_pain", "score": s, "evidence_ids": ["e"]}]}
    return ideas, rec


def test_confusion_agreement_false_go():
    pairs = [("GO", "GO"), ("NO-GO", "GO"), ("PIVOT", "NO-GO"), ("NO-GO", "NO-GO")]
    m = ec.confusion(pairs)
    assert m["NO-GO"]["GO"] == 1 and m["GO"]["GO"] == 1 and sum(map(sum, (r.values() for r in m.values()))) == 4
    assert ec.agreement(pairs) == 0.5 and ec.false_go(pairs) == 1


def test_load_skips_comments():
    ideas = ec.load_jsonl(__import__("pathlib").Path(__file__).parents[2] / "eval/labelled_ideas.jsonl")
    assert len(ideas) >= 40 and {i["human_verdict"] for i in ideas} == set(ec.LABELS)
    assert all("labeller_1" in i and i["labelled_by"].startswith("DRAFT") for i in ideas)


def test_offline_and_tuning():
    ideas, rec = mk()
    pr = ec.offline_predict(ideas, rec, fake_verdict)
    assert pr["i0"]["verdict"] == "GO" and pr["i2"]["verdict"] == "NO-GO"
    # tuning from a deliberately bad starting config must not worsen train, and reports holdout
    r = tune.run(ideas, rec, fake_verdict, {"T_go": 95, "T_no": 20, "floor": 1.5})
    assert r["train_after"]["agreement"] >= r["train_before"]["agreement"]
    assert r["train_after"]["false_go"] <= r["train_before"]["false_go"]
    assert r["n_holdout"] > 0 and "holdout_after" in r and r["proposed"]["T_no"] < r["proposed"]["T_go"]
    assert "Proposed" in tune.report(r)


def test_split_deterministic():
    ideas, _ = mk()
    assert tune.split(ideas) == tune.split(ideas)


def _paths(tmp_path, ideas, rec, base):
    (tmp_path / "l.jsonl").write_text("# c\n" + "\n".join(map(json.dumps, ideas)))
    (tmp_path / "r.jsonl").write_text("\n".join(map(json.dumps, rec.values())))
    (tmp_path / "b.json").write_text(json.dumps(base))
    return ["--offline", "--labelled", str(tmp_path / "l.jsonl"), "--recorded", str(tmp_path / "r.jsonl"),
            "--baseline", str(tmp_path / "b.json"), "--out-dir", str(tmp_path / "out"), "--engine", "test_eval:fake_verdict"]


def test_run_eval_exit_codes(tmp_path):
    ideas, rec = mk()
    args = _paths(tmp_path, ideas, rec, {"min_agreement": 0.9})
    with pytest.raises(SystemExit) as e:
        run_eval.main(args)
    assert e.value.code == 0
    res = json.loads(next((tmp_path / "out").glob("eval_*.json")).read_text())
    assert res["agreement"] == 1.0 and res["false_go"] == 0
    (tmp_path / "b.json").write_text(json.dumps({"min_agreement": 1.01}))
    with pytest.raises(SystemExit) as e:
        run_eval.main(args)
    assert e.value.code == 1
