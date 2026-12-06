"""Shared helpers: prompt format (must match services/scorer/src/main.py build_messages), loaders, exclusions."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DIMS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
MAX_EVIDENCE = 10  # same cap as validators/src/agents.py


def load_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def scorer_heuristic():
    return load_path("scorer_heuristic", ROOT / "services/scorer/src/heuristic.py")


def validator_features():
    return load_path("validator_features", ROOT / "services/validators/src/features.py")


def load_rubric(dim: str, rubrics_dir: Path | None = None) -> dict:
    p = (rubrics_dir or ROOT / "rubrics") / f"{dim}.yaml"
    r = yaml.safe_load(p.read_text()) if p.exists() else {}
    r.setdefault("dimension", dim)
    r.setdefault("version", "1")
    return r


def rubric_tag(r: dict) -> str:
    v = str(r["version"])
    return f"{r['dimension']}@{v if v.startswith('v') else 'v' + v}"


def system_prompt(dim: str, tag: str) -> str:
    return f"Score the idea on {dim} using rubric {tag}. Reply with JSON only."


def user_prompt(idea: str, evidence: list[dict], features: dict) -> str:
    ev = "\n".join(f"[{e['evidence_id']}] {e['quote']}" for e in evidence)
    return f"IDEA: {idea}\nEVIDENCE:\n{ev}\nFEATURES: {json.dumps(features, sort_keys=True, default=str)}"


def assistant_json(score: float, confidence: float, ids: list[str], reason: str) -> str:
    return json.dumps({"score": score, "confidence": confidence, "evidence_ids": ids, "reason": reason})


def parse_user(user: str) -> tuple[str, list[dict], dict]:
    m = re.match(r"IDEA: (.*)\nEVIDENCE:\n(.*)\nFEATURES: (.*)$", user, re.S)
    idea, ev, feats = m.groups()
    evidence = []
    for line in ev.split("\n"):
        mm = re.match(r"\[([^\]]+)\] (.*)", line)
        if mm:
            evidence.append({"evidence_id": mm.group(1), "quote": mm.group(2)})
    return idea, evidence, json.loads(feats)


def norm(t: str) -> str:
    return re.sub(r"\W+", " ", t.lower()).strip()


def labelled_exclusions(path: Path | None = None) -> tuple[set[str], list[str]]:
    """ids and normalised texts of eval/labelled_ideas.jsonl ('#' lines are comments). Empty if file absent."""
    path = path or ROOT / "eval/labelled_ideas.jsonl"
    ids, texts = set(), []
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip() and not line.startswith("#"):
                r = json.loads(line)
                ids.add(str(r.get("id", "")))
                texts.append(norm(r.get("idea", "")))
    return ids, texts


def is_excluded(idea_id: str, idea: str, ids: set[str], texts: list[str]) -> bool:
    n = norm(idea)
    return idea_id in ids or any(t and (t in n or n in t) for t in texts)


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def write_jsonl(p: Path, rows: list[dict]):
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
