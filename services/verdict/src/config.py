"""Config loading: VERDICT_CONFIG env, else config/verdict.yaml found by walking up from here / cwd."""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml


def _find(rel: str) -> Path | None:
    for start in (Path(__file__).resolve(), Path.cwd().resolve()):
        for d in [start, *start.parents]:
            if (d / rel).is_file():
                return d / rel
    return None


def rubrics_version() -> str:
    # RUBRICS_REGISTRY env overrides; if registry absent in the image fall back to r1
    p = Path(os.environ["RUBRICS_REGISTRY"]) if os.getenv("RUBRICS_REGISTRY") else _find("rubrics/registry.yaml")
    if p and p.is_file():
        return str(yaml.safe_load(p.read_text()).get("rubrics_version", "r1"))
    return "r1"


def load_config() -> dict:
    p = Path(os.environ["VERDICT_CONFIG"]) if os.getenv("VERDICT_CONFIG") else _find("config/verdict.yaml")
    if not p or not p.is_file():
        raise FileNotFoundError("verdict config not found (set VERDICT_CONFIG)")
    cfg = yaml.safe_load(p.read_text())
    cfg.setdefault("versions", {})["rubrics"] = rubrics_version()
    return cfg


def merge(base: dict, override: dict | None) -> dict:
    """Two-level merge of a request-supplied config override onto the file config."""
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            for k2, v2 in v.items():
                if isinstance(v2, dict) and isinstance(out[k].get(k2), dict):
                    out[k][k2].update(v2)
                else:
                    out[k][k2] = v2
        else:
            out[k] = v
    return out
