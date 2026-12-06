"""CI retrieval gates: hybrid recall@5 / MRR must not drop below baseline.json (fixture corpus + real snapshot)."""
import json
import pathlib

import harness

BASE = json.loads((pathlib.Path(__file__).parent / "baseline.json").read_text())


def test_hybrid_recall_gate(fixture_corpus):
    res = harness.evaluate(fixture_corpus, harness.load_jsonl(harness.QUERIES))
    base = BASE["fixture"]
    print(json.dumps(res))
    assert res["hybrid"]["n"] >= 20
    assert res["hybrid"]["recall@5"] >= base["hybrid_recall@5"], res
    assert res["hybrid"]["mrr"] >= base["hybrid_mrr"], res


def test_snapshot_gate(snapshot_corpus):
    qs = harness.load_jsonl(harness.SNAPSHOT_QUERIES)
    assert len(qs) >= 25
    res = harness.evaluate(snapshot_corpus, qs)["hybrid"]
    held = harness.evaluate(snapshot_corpus, [q for q in qs if q["split"] == "heldout"])["hybrid"]
    base = BASE["snapshot"]
    print(json.dumps({"all": res, "heldout": held}))
    assert res["n"] >= 25
    assert res["recall@5"] >= base["hybrid_recall@5"], res
    assert res["mrr"] >= base["hybrid_mrr"], res
    assert held["recall@5"] >= base["heldout_hybrid_recall@5"], held
