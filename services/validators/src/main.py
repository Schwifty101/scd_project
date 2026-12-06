"""M9 validators: evidence -> features (code) -> 4 parallel scorer agents -> 6 DimensionScores + gates."""
from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel

from idea_common.embed import tokens
from idea_common.schemas import DIMENSIONS, DimensionScore, Evidence, Gates, Profile
from idea_common.svc import make_app

from . import agents, features as F

app = make_app("validators")


class ValidateRequest(BaseModel):
    run_id: str = ""
    idea: str
    profile: Profile = Profile()
    evidence: list[Evidence] | None = None


class ValidateResponse(BaseModel):
    scores: list[DimensionScore]
    gates: Gates
    evidence: list[Evidence]
    missing: list[str] = []
    clarifying_questions: list[str] = []


def queries(idea: str) -> list[tuple[str, str | None]]:
    idea = idea[:200]
    cat = " ".join(tokens(idea)[:6])
    return [(idea, "complaint"), (f"{idea} complaints frustrated", "complaint"), (idea, "product"),
            (f"alternatives to {idea}", "product"), (cat, "product")]


def retrieve(run_id: str, idea: str) -> list[Evidence]:
    seen: dict[str, Evidence] = {}
    for q, kind in queries(idea):
        for e in agents.kb_search(run_id, "validators.retrieve", q, kind):
            seen.setdefault(e.evidence_id, e)
    return F.relevant(idea, list(seen.values()))


def clarify(req: ValidateRequest, f: dict) -> list[str]:
    """Only questions whose answer would change a score or gate. Max 2."""
    qs, p = [], req.profile
    if len(tokens(req.idea)) < 6:
        qs.append("Who is the target user and what exact problem does this solve? (the idea is too vague to find evidence or judge demand)")
    budget_default = "hours_per_week" not in p.model_fields_set
    ratio = f["effort_hours"] / max(1.0, p.total_hours)
    if budget_default and 0.4 <= ratio <= 2.5:
        qs.append(f"How many hours per week can you commit? Estimated effort is ~{f['effort_hours']:.0f}h; feasibility flips around your budget.")
    if f["skill_match"] is None and f["required_skills"]:
        qs.append(f"Which of these skills do you have: {', '.join(f['required_skills'])}? (affects feasibility and learning)")
    if f["scope_spread"] > 2:
        qs.append("Is this a minimal prototype or a full product? Effort estimates differ by more than 2x.")
    return qs[:2]


@app.post("/validate", response_model=ValidateResponse)
def validate(req: ValidateRequest) -> ValidateResponse:
    rid = req.run_id
    given = req.evidence is not None
    evidence = F.relevant(req.idea, req.evidence) if given else retrieve(rid, req.idea)  # orchestrator's deep search is unfiltered top-k
    niches_raw, _ = agents.call(rid, "validators.features", "KB_URL", "/niches", {}, timeout=15, method="get")
    niches = niches_raw.get("niches", []) if isinstance(niches_raw, dict) else (niches_raw or [])
    f = F.compute_features(req.idea, req.profile, evidence, niches, rid)

    pool = {e.evidence_id: e for e in evidence}
    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {a: ex.submit(agents.run_agent, a, rid, req.idea, req.profile, evidence, f, not given, pool, lock)
                for a in agents.AGENTS}
        res = {a: fu.result() for a, fu in futs.items()}
    by_dim = {s.dimension: s for ss, _ in res.values() for s in ss}
    errors = [e for _, errs in res.values() for e in errs]

    missing = list(dict.fromkeys(errors))
    if not evidence:
        missing.append("no evidence found in knowledge base for this idea")
    else:
        if not f["complaint_count"]:
            missing.append("no complaint/pain evidence")
        if not f["product_count"]:
            missing.append("no competitor/product evidence")
    if f["trend_growth"] is None:
        missing.append("trend: no niche series or dated evidence")
    if f["skill_match"] is None:
        missing.append("profile skills unknown")

    all_ev = list(pool.values())  # base evidence + whatever the agents' own kb searches added
    gates = Gates(n_sources=f["n_sources"], n_platforms=f["n_platforms"],
                  effort_hours=f["effort_hours"], risk_blocker=f["risk_blocker"], duplicate_product=f["duplicate_product"])
    return ValidateResponse(scores=[by_dim[d] for d in DIMENSIONS], gates=gates, evidence=all_ev, missing=missing,
                            clarifying_questions=clarify(req, f))
