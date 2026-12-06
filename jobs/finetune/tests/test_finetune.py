import csv
import json
import shutil

import pytest

import apply_checked
import build_dataset as B
import evaluate
import metrics as M
from common import DIMS, is_excluded, labelled_exclusions, parse_user, read_jsonl, system_prompt
from synth import synthetic_cards


@pytest.fixture(scope="module")
def ds(tmp_path_factory):
    out = tmp_path_factory.mktemp("ds")
    stats = B.build(synthetic_cards(), out, target=420, corpus="synthetic")
    return out, stats


def test_metrics():
    assert M.mae([1, 3], [2, 5]) == 1.5 and M.mae([], []) is None
    assert M.within([1, 3, 5], [2, 5, 5], 1) == pytest.approx(2 / 3)
    ok = '{"score": 3, "confidence": 0.5, "evidence_ids": ["a"], "reason": "x"}'
    parsed = [M.parse_output(t) for t in (ok, "garbage", '{"score": 9, "confidence": 1}', f"prefix {ok} suffix")]
    assert [p is not None for p in parsed] == [True, False, False, True]
    assert M.valid_json_rate(parsed) == 0.5
    assert M.real_evidence_share([parsed[0], None, parsed[3]], [{"a"}, {"a"}, set()]) == 0.5
    s = M.summarize([ok, "bad"], [4, 1], [{"a"}, {"a"}], [0.1, 0.3], 0.001)
    assert s["mae"] == 1 and s["n_valid"] == 1 and s["latency_s"] == pytest.approx(0.2)


def test_dataset_size_levels_and_format(ds):
    out, stats = ds
    assert stats["rows"] >= 300
    meta = read_jsonl(out / "meta.jsonl")
    for d in DIMS:
        assert {m["level"] for m in meta if m["dimension"] == d} == set(range(6)), d
    row = read_jsonl(out / "all.jsonl")[0]
    assert [m["role"] for m in row["messages"]] == ["system", "user", "assistant"]
    m0 = next(m for m in meta if m["id"] == row["id"])
    assert row["messages"][0]["content"] == system_prompt(m0["dimension"], f"{m0['dimension']}@v1")
    a = json.loads(row["messages"][2]["content"])
    _, ev, _ = parse_user(row["messages"][1]["content"])
    assert set(a) == {"score", "confidence", "evidence_ids", "reason"} and set(a["evidence_ids"]) <= {e["evidence_id"] for e in ev}
    assert all(m["label_source"] == "heuristic" and m["human_checked"] is False for m in meta)


def test_split_is_by_idea(ds):
    out, _ = ds
    meta = read_jsonl(out / "meta.jsonl")
    seen = {}
    for m in meta:
        assert seen.setdefault(m["idea_id"], m["split"]) == m["split"]
    n = {s: sum(m["split"] == s for m in meta) for s in ("train", "val", "test")}
    assert n["train"] > n["test"] >= 60 and n["val"] > 0
    assert sum(1 for _ in open(out / "test.jsonl")) == n["test"]


def test_to_check_csv(ds):
    out, _ = ds
    rows = list(csv.DictReader(open(out / "to_check.csv")))
    assert len(rows) >= 60 and list(rows[0]) == ["id", "idea", "dimension", "evidence", "draft_score", "draft_reason", "human_score", "checked_by"]
    assert all(r["human_score"] == "" and r["checked_by"] == "" for r in rows)  # never pre-filled
    test_ids = {m["id"] for m in read_jsonl(out / "meta.jsonl") if m["split"] == "test"}
    assert {r["id"] for r in rows} <= test_ids


def test_excludes_labelled_ideas(tmp_path):
    lab = tmp_path / "lab.jsonl"
    cards = synthetic_cards()
    victim = next(c for c in cards if c["kind"] == "product")
    idea_text = B.card_text(victim).split(": ", 1)[-1]
    lab.write_text("# comment\n" + json.dumps({"id": "zz", "idea": idea_text}) + "\n")
    ids, texts = labelled_exclusions(lab)
    assert is_excluded(victim["id"], idea_text, ids, texts)
    B.build(cards, tmp_path / "o", target=60, exclude_path=lab, max_ideas=200)
    assert victim["id"] not in {m["idea_id"] for m in read_jsonl(tmp_path / "o/meta.jsonl")}
    assert labelled_exclusions(tmp_path / "missing.jsonl") == (set(), [])


def test_apply_checked_only_merges_real_human_rows(ds, tmp_path):
    out, _ = ds
    d = tmp_path / "d"
    shutil.copytree(out, d)
    rows = list(csv.DictReader(open(d / "to_check.csv")))
    rows[0]["human_score"], rows[0]["checked_by"] = "5", "alice"
    rows[1]["human_score"] = "3"                      # no checked_by -> rejected
    rows[2]["human_score"], rows[2]["checked_by"] = "9", "bob"   # out of range -> rejected
    with open(d / "to_check.csv", "w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader(), w.writerows(rows)
    r = apply_checked.apply(d / "to_check.csv", d)
    assert r["merged"] == 1 and len(r["rejected_rows"]) == 2
    meta = {m["id"]: m for m in read_jsonl(d / "meta.jsonl")}
    assert meta[rows[0]["id"]]["human_checked"] and not meta[rows[1]["id"]]["human_checked"]
    t = next(x for x in read_jsonl(d / "test.jsonl") if x["id"] == rows[0]["id"])
    assert json.loads(t["messages"][2]["content"])["score"] == 5


def test_evaluate_marks_unavailable_and_runs_hosted_stub(ds, tmp_path, monkeypatch):
    out, _ = ds
    monkeypatch.delenv("MODEL_PATH", raising=False)
    monkeypatch.delenv("BASE_MODEL_PATH", raising=False)
    res = tmp_path / "res"
    evaluate.main(["--data", str(out), "--out", str(res), "--allow-unchecked"])
    md = (res / "comparison.md").read_text()
    assert "NOT RUN" in md and "UNCHECKED DRAFT" in md and "STUB" in md and "did not help" in md
    j = json.loads((res / "comparison.json").read_text())
    assert j["hosted"]["summary"]["valid_json"] == 1.0 and j["hosted"]["summary"]["mae"] == 0
    assert "not_run" in j["finetuned"] and "not_run" in j["base"]


def test_evaluate_refuses_unchecked_by_default(ds, tmp_path):
    out, _ = ds
    evaluate.main(["--data", str(out), "--out", str(tmp_path), "--backends", "hosted"])
    assert "NOT RUN: no hand-checked" in (tmp_path / "comparison.md").read_text()
