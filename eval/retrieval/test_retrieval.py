"""CI retrieval gate: hybrid recall@5 on the fixture corpus must not drop below baseline.json."""
import json
import pathlib

import harness


def test_hybrid_recall_gate(fixture_corpus):
    res = harness.evaluate(fixture_corpus, harness.load_jsonl(harness.QUERIES))
    base = json.loads((pathlib.Path(__file__).parent / "baseline.json").read_text())
    print(json.dumps(res))
    assert res["hybrid"]["n"] >= 20
    assert res["hybrid"]["recall@5"] >= base["hybrid_recall@5"], res
    assert res["hybrid"]["mrr"] >= base["hybrid_mrr"], res
