"""Merge the HUMAN-corrected to_check.csv into the test set. Run only after people filled human_score + checked_by.

  python apply_checked.py --csv data/to_check.csv --data data
A row counts only if human_score is a number in [0,5] AND checked_by is non-empty. Nothing is invented: rows left
blank stay human_checked=false and are ignored by evaluate.py's 'hand-checked' metrics.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from common import HERE, read_jsonl, write_jsonl


def valid_rows(csv_path: Path) -> tuple[dict[str, tuple[float, str]], list[str]]:
    ok, bad = {}, []
    for r in csv.DictReader(open(csv_path, newline="")):
        hs, who = (r.get("human_score") or "").strip(), (r.get("checked_by") or "").strip()
        if not hs and not who:
            continue  # not checked yet
        try:
            v = float(hs)
            assert 0 <= v <= 5 and who
            ok[r["id"]] = (v, who)
        except (ValueError, AssertionError):
            bad.append(r["id"])
    return ok, bad


def apply(csv_path: Path, data: Path) -> dict:
    fixes, bad = valid_rows(csv_path)
    meta = read_jsonl(data / "meta.jsonl")
    test_ids = {m["id"] for m in meta if m["split"] == "test"}
    fixes = {k: v for k, v in fixes.items() if k in test_ids}  # only test-set rows are merged
    changed = 0
    for fn in ("test.jsonl", "all.jsonl"):
        rows = read_jsonl(data / fn)
        for r in rows:
            if r["id"] in fixes:
                a = json.loads(r["messages"][-1]["content"])
                if a["score"] != fixes[r["id"]][0]:
                    changed += fn == "test.jsonl"
                a["score"] = fixes[r["id"]][0]
                r["messages"][-1]["content"] = json.dumps(a)
        write_jsonl(data / fn, rows)
    for m in meta:
        if m["id"] in fixes:
            m.update(human_checked=True, label_source="human", checked_by=fixes[m["id"]][1])
    write_jsonl(data / "meta.jsonl", meta)
    return {"merged": len(fixes), "score_changed": changed, "rejected_rows": bad,
            "test_rows": len(test_ids), "human_checked_total": sum(m["human_checked"] for m in meta)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(HERE / "data/to_check.csv"))
    ap.add_argument("--data", default=str(HERE / "data"))
    a = ap.parse_args()
    print(json.dumps(apply(Path(a.csv), Path(a.data)), indent=1))
