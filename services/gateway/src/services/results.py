"""Persist orchestrator results (verdict + dimension_scores + versions; discover -> generated ideas)."""
import logging

from ..db import db
from ..repositories import ideas as ideas_repo
from ..repositories import runs as runs_repo
from . import cache

log = logging.getLogger("gateway")


def verdict_of(result: dict) -> dict | None:
    """Accept {verdict:{...}} / {new_verdict:{...}} (nested) or a flat Verdict. Carries evidence list along for the UI's links."""
    v = result.get("new_verdict")
    if not isinstance(v, dict):
        v = result.get("verdict")
    if isinstance(v, str):  # flat Verdict
        v = result
    if not isinstance(v, dict):
        return None
    ev = result.get("evidence")
    return {**v, "evidence": ev} if ev and "evidence" not in v else v


def persist(run_id: str, idea_id: str | None, version: int, type_: str, result: dict):
    with db() as c:
        run = runs_repo.get_run(c, run_id)
        if type_ == "discover":
            uid = run and run["user_id"]
            ranked = result.get("ranked") or result.get("ideas") or []
            if uid:
                for it in ranked:
                    if not isinstance(it, dict):
                        continue
                    idea = it.get("idea") if isinstance(it.get("idea"), dict) else it
                    title = idea.get("title") or (it.get("idea") if isinstance(it.get("idea"), str) else "") or "Generated idea"
                    text = idea.get("pitch") or idea.get("text") or title
                    iid = ideas_repo.create_idea(c, uid, title, "generated")
                    ideas_repo.add_version(c, iid, 1, f"{title}\n{text}" if text != title else title)
                    v = verdict_of(it)
                    if v:
                        ideas_repo.save_verdict(c, iid, 1, run_id, v)
            else:
                log.warning("discover result for unknown run %s: stored on run only", run_id)
        elif idea_id:
            v = verdict_of(result)
            if ideas_repo.max_version(c, idea_id) < version:  # whatif/challenge: new version, text from result or carried over
                prev = ideas_repo.version_text(c, idea_id, version - 1)
                txt = result.get("idea_text")
                ideas_repo.add_version(c, idea_id, version, txt if isinstance(txt, str) and txt else prev)
            if v:
                ideas_repo.save_verdict(c, idea_id, version, run_id, v)
        runs_repo.finish_run(c, run_id, type_ if type_ in ("validate", "discover") else "validate", idea_id, result)
        cost = result.get("cost_usd") or result.get("spend_usd") or 0
        runs_repo.upsert_trace(c, run_id, cost, result.get("latency_ms") or 0, "done")
    k = cache.key_of_run(run_id)
    if k and type_ in ("validate", "discover"):
        cache.put(k, result)
