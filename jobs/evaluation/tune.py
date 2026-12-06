"""Grid-search T_go / T_no / floor over recorded scores: max agreement, min false-GO, train/holdout split.
Proposes config values; never edits config/verdict.yaml. python jobs/evaluation/tune.py [--engine mod:fn]
ponytail: config override keys (T_go, T_no, floor) assumed top-level in VerdictRequest.config; adjust KEYS if the
verdict agent names them differently."""
from __future__ import annotations

import argparse
import difflib
import hashlib
import itertools
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import evalcore as ec  # noqa: E402

KEYS = ("T_go", "T_no", "floor")
GRID = {"T_go": [60, 65, 70, 75, 80], "T_no": [40, 45, 50, 55], "floor": [1.0, 1.5, 2.0]}
FALSE_GO_PENALTY = 3.0  # one false-GO costs 3 agreements: GO on a doomed idea is the expensive mistake


def split(ideas, holdout=0.3):
    """Deterministic by id hash so the split never changes between runs."""
    h = [i for i in ideas if int(hashlib.md5(i["id"].encode()).hexdigest(), 16) % 100 < holdout * 100]
    ids = {i["id"] for i in h}
    return [i for i in ideas if i["id"] not in ids], h


def evaluate(ideas, recorded, fn, cfg):
    pr = ec.offline_predict(ideas, recorded, fn, cfg)
    return ec.summarize(ideas, {k: v["verdict"] for k, v in pr.items()})


def objective(s):
    return s["agreement"] * s["n"] - FALSE_GO_PENALTY * s["false_go"]


def search(train, recorded, fn, base_cfg, grid=GRID):
    """Best grid point on train. Ties -> closest to current config (avoid needless movement = less overfit)."""
    best = None
    for vals in itertools.product(*(grid[k] for k in KEYS)):
        cfg = {**base_cfg, **dict(zip(KEYS, vals))}
        if cfg["T_no"] >= cfg["T_go"]:
            continue
        s = evaluate(train, recorded, fn, cfg)
        dist = sum(abs(cfg[k] - base_cfg.get(k, cfg[k])) / max(1, abs(cfg[k])) for k in KEYS)
        key = (objective(s), -dist)
        if best is None or key > best[0]:
            best = (key, cfg, s)
    return best[1], best[2]


def run(ideas, recorded, fn, base_cfg):
    ideas = [i for i in ideas if i["id"] in recorded]
    train, hold = split(ideas)
    cfg, train_after = search(train, recorded, fn, base_cfg)
    return {"proposed": {k: cfg[k] for k in KEYS}, "train_before": evaluate(train, recorded, fn, base_cfg),
            "train_after": train_after, "holdout_before": evaluate(hold, recorded, fn, base_cfg),
            "holdout_after": evaluate(hold, recorded, fn, cfg), "n_train": len(train), "n_holdout": len(hold)}


def report(r) -> str:
    o = ["# Verdict tuning", "", f"Proposed: `{r['proposed']}` (train {r['n_train']}, holdout {r['n_holdout']}).",
         "Selection on train only (agreement minus 3x false-GO). Trust the holdout row; if it is not better, do not adopt.", ""]
    for part in ("train_before", "train_after", "holdout_before", "holdout_after"):
        s = r[part]
        o += [f"## {part}", f"agreement {s['agreement']:.1%}, false-GO {s['false_go']} {s['false_go_ids']}", "",
              ec.matrix_md(s["confusion"]), ""]
    return "\n".join(o)


def yaml_diff(path: Path, proposed: dict) -> str:
    cur = yaml.safe_load(path.read_text()) if path.exists() else {}
    new = {**cur, "thresholds": {**(cur.get("thresholds") or {}), **proposed}}
    a, b = yaml.safe_dump(cur, sort_keys=True), yaml.safe_dump(new, sort_keys=True)
    return "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), "current", "proposed"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--labelled", default=str(ROOT / "eval/labelled_ideas.jsonl"))
    p.add_argument("--recorded", default=str(ROOT / "eval/recorded_scores.jsonl"))
    p.add_argument("--config", default=str(ROOT / "config/verdict.yaml"))
    p.add_argument("--out", default=str(ROOT / "eval/results/tuning.md"))
    p.add_argument("--engine")
    p.add_argument("--verdict-url", default="http://verdict:8000")
    a = p.parse_args()
    base = yaml.safe_load(Path(a.config).read_text()) if Path(a.config).exists() else {}
    base = {"T_go": 70, "T_no": 50, "floor": 1.5, **{k: v for k, v in ((base or {}).get("thresholds") or base or {}).items() if k in KEYS}}
    fn = ec.make_engine_fn(a.verdict_url, a.engine)
    r = run(ec.load_jsonl(a.labelled), {x["id"]: x for x in ec.load_jsonl(a.recorded)}, fn, base)
    d = yaml_diff(Path(a.config), r["proposed"])
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(report(r) + "\n## config diff (NOT applied)\n\n```diff\n" + d + "```\n")
    print(report(r))
    print(d)


if __name__ == "__main__":
    main()
