"""Prompt/rubric registry: name, version, sha256 of each file, so a verdict's recorded versions are checkable."""
from __future__ import annotations

import hashlib
import json
from idea_common.svc import repo_root
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(os.getenv("REPO_ROOT", repo_root(__file__)))
VER = re.compile(r"@(v\d+)")


def results_dir() -> Path:
    d = Path(os.getenv("RESULTS_DIR", ROOT / "eval" / "results"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def scan(dirs: list[str] | None = None) -> list[dict]:
    dirs = dirs or [d for d in os.getenv("REGISTRY_DIRS", "prompts,rubrics").split(",") if d]
    out = []
    for d in dirs:
        base = Path(d) if Path(d).is_absolute() else ROOT / d
        rubric_ver = None
        if (base / "registry.yaml").exists():
            rubric_ver = (yaml.safe_load((base / "registry.yaml").read_text()) or {}).get("rubrics_version")
        for f in sorted(base.glob("*")):
            if not f.is_file() or f.suffix not in (".md", ".yaml", ".yml", ".txt"):
                continue
            data = f.read_bytes()
            head = "\n".join(data.decode(errors="ignore").splitlines()[:5])
            m = VER.search(head) or VER.search(f.stem)
            out.append({"name": f"{base.name}/{f.name}", "version": m.group(1) if m else (rubric_ver or "unversioned"),
                        "sha256": hashlib.sha256(data).hexdigest()})
    return out


def snapshot() -> dict:
    snap = {"ts": ts(), "items": scan()}
    path = results_dir() / f"registry_{snap['ts']}.json"
    path.write_text(json.dumps(snap, indent=2))
    return {**snap, "path": str(path)}
