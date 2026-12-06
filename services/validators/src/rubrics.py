"""Load rubrics/<dimension>.yaml (dimension, version, scale, anchors{0..5}, features[], output_schema, examples[])."""
from __future__ import annotations

from idea_common.svc import repo_root
import os
from pathlib import Path

import yaml


def rubrics_dir() -> Path:
    return Path(os.getenv("RUBRICS_DIR", str(repo_root(__file__) / "rubrics")))


def load(dimension: str) -> tuple[dict, bool]:
    """-> (rubric, found). Missing file gives a stub rubric so scoring degrades instead of crashing."""
    p = rubrics_dir() / f"{dimension}.yaml"
    if p.exists():
        r = yaml.safe_load(p.read_text()) or {}
        r.setdefault("dimension", dimension)
        r.setdefault("version", "v1")
        return r, True
    return {"dimension": dimension, "version": "missing", "anchors": {}}, False
