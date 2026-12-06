from fastapi import HTTPException
from idea_common.schemas import DIMENSIONS

from ..db import db
from ..repositories import ideas as repo
from . import cache, clients, results


def _own(c, iid, uid):
    i = repo.get_idea(c, iid, uid)
    if not i:
        raise HTTPException(404, "idea not found")
    return i


def list_(uid):
    with db() as c:
        return repo.list_ideas(c, uid)


def versions(iid, uid):
    with db() as c:
        _own(c, iid, uid)
        return repo.versions(c, iid)


def compare(a, b, uid):
    out = []
    with db() as c:
        for iid in (a, b):
            i = _own(c, iid, uid)
            lv = repo.latest_verdict(c, iid)
            v = lv["payload"] if lv else {}
            dims = {s["dimension"]: {"score": s.get("score"), "confidence": s.get("confidence"), "abstained": s.get("abstained", False)}
                    for s in v.get("scores", [])}
            out.append({"idea_id": iid, "title": i["title"], "verdict": v.get("verdict"), "score": v.get("score"),
                        "confidence": v.get("confidence"), "stability": v.get("stability"), "dimensions": dims})
    return {"dimensions": DIMENSIONS, "ideas": out}


def challenge(iid, uid, body):
    with db() as c:
        _own(c, iid, uid)
        lv = repo.latest_verdict(c, iid)
        ver = repo.max_version(c, iid)
    run_id = cache.orch_run(body.run_id or (lv["run_id"] if lv else ""))
    out = clients.orch("POST", "/challenge", {"run_id": run_id, "idea_id": iid, "claim": body.claim,
                                              "evidence_ids": body.evidence_ids, "dimension": body.dimension})
    nv = out.get("new_verdict") if isinstance(out, dict) else None
    if isinstance(nv, dict):  # 'removed' -> re-scored verdict, stored on the same version under its own run key
        with db() as c:
            repo.save_verdict(c, iid, ver, f"{run_id}-ch{abs(hash(body.claim)) % 10**6}", nv)
    return out


def whatif(iid, uid, body):
    with db() as c:
        _own(c, iid, uid)
        cur = repo.max_version(c, iid)
        lv = repo.latest_verdict(c, iid)
        base = body.version or cur
        prev = repo.version_text(c, iid, base)
    run_id = cache.orch_run(body.run_id or (lv["run_id"] if lv else ""))
    change = dict(body.change) if isinstance(body.change, dict) else {"hint": body.change}  # orchestrator wants an object
    change.setdefault("idea_text", prev)  # don't depend on the orchestrator still holding the run
    out = clients.orch("POST", "/whatif", {"idea_id": iid, "version": base, "run_id": run_id, "change": change, "new_version": cur + 1},
                      timeout=900)  # re-runs all scorers; 5+ minutes on the rate-limited free-tier model
    new_v = out["version"] if isinstance(out.get("version"), int) and out["version"] > cur else cur + 1
    res = out["result"] if isinstance(out.get("result"), dict) else dict(out)
    res.setdefault("idea_text", f"{prev}\n[what-if] {body.change}")
    results.persist(out.get("run_id") or f"{run_id}-v{new_v}", iid, new_v, "whatif", res)
    return {**out, "version": new_v, "idea_id": iid}
