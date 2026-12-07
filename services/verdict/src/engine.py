"""M11 verdict engine. Pure, deterministic, no LLM, no I/O."""
from __future__ import annotations

from idea_common.schemas import DIMENSIONS, DimensionScore, Verdict, VerdictRequest

CORE = DIMENSIONS[:5]  # floor / weakest apply to the first five; learning only weights
HINTS = {
    "demand_pain": "demand_pain: target a segment with more documented complaints and evidence",
    "competition": "competition: narrow to a less crowded segment",
    "differentiation": "differentiation: add features competitors lack, backed by gap evidence",
    "feasibility": "feasibility: cut scope or lean on skills you already have",
    "risk": "risk: remove or mitigate the flagged legal/safety risks",
    "learning": "learning: choose a stack or feature that stretches your skills toward your interests",
}


def _r(x: float) -> float:  # kill float noise so exact thresholds (70.0) compare right
    return round(x, 6)


def total_score(S: dict, W: dict) -> float:
    return _r(sum(W[d] * S[d] for d in DIMENSIONS) / 5)


def decide(S: dict, W: dict, t: dict) -> tuple[str, float, str]:
    """-> (label, score 0-100, weakest dimension) for scored verdicts."""
    total = total_score(S, W)
    weakest = min(CORE, key=lambda d: S[d])  # ties -> first in order
    breach = any(_r(S[d]) < t["floor"] for d in CORE)
    if total >= t["T_go"] and not breach:
        return "GO", total, weakest
    if total >= t["T_no"] or breach:
        return "PIVOT", total, weakest
    return "NO-GO", total, weakest


def shift_weights(W: dict, dim: str, pct: float) -> dict:
    """Move one weight by pct%, spread the delta over the others proportionally; total unchanged."""
    tot = sum(W.values())
    new = W[dim] * (1 + pct / 100)
    rest = tot - W[dim]
    k = (tot - new) / rest if rest else 1
    return {d: (new if d == dim else w * k) for d, w in W.items()}


def sensitivity(S: dict, W: dict, conf: dict, t: dict, base: str) -> dict:
    pct = t["sensitivity_pct"]
    flips, runs = [], 0
    for d in DIMENSIONS:
        for sign in (1, -1):
            runs += 1
            lab, sc, _ = decide(S, shift_weights(W, d, sign * pct), t)
            if lab != base:
                flips.append({"what": f"{d} weight {sign * pct:+g}%", "new_verdict": lab, "new_score": round(sc, 2)})
    weak = min(DIMENSIONS, key=lambda d: conf[d])  # least-confident, ties -> first
    for sign in (1, -1):
        runs += 1
        S2 = {**S, weak: min(5.0, max(0.0, S[weak] + sign))}
        lab, sc, _ = decide(S2, W, t)
        if lab != base:
            flips.append({"what": f"{weak} score {sign:+d}", "new_verdict": lab, "new_score": round(sc, 2)})
    return {"runs": runs, "flipped": len(flips), "flips": flips}


def whatif_options(S: dict, W: dict, conf: dict, t: dict) -> list[dict]:
    """Smallest per-dimension raise (0.5 steps) reaching GO; prefer one that is also STABLE."""
    out = []
    for d in DIMENSIONS:
        first_go = None
        pick = None
        x = S[d] + 0.5
        while x <= 5 + 1e-9:
            S2 = {**S, d: x}
            lab, sc, _ = decide(S2, W, t)
            if lab == "GO":
                stable = sensitivity(S2, W, conf, t, "GO")["flipped"] == 0
                cand = {"change": HINTS[d], "dimension": d, "from": S[d], "to": x,
                        "new_score": round(sc, 2), "new_verdict": "GO", "stable": stable}
                first_go = first_go or cand
                if stable:
                    pick = cand
                    break
            x += 0.5
        if pick or first_go:
            out.append(pick or first_go)
    return sorted((o for o in out if o), key=lambda o: (o["to"] - o["from"], DIMENSIONS.index(o["dimension"])))


def _adjust(req: VerdictRequest, t: dict) -> dict[str, DimensionScore]:
    by = {s.dimension: s for s in req.scores}
    n_obj = {d: 0 for d in DIMENSIONS}
    for o in req.objections:
        if o.get("dimension") in n_obj:
            n_obj[o["dimension"]] += 1
    out = {}
    for d in DIMENSIONS:
        s = by.get(d) or DimensionScore(dimension=d, score=0, confidence=0, abstained=True, reason="no score supplied")
        n = n_obj[d]
        if n:
            pen = min(t["objection_cap"], n * t["objection_penalty"])
            s = s.model_copy(update={
                "score": max(0.0, s.score - pen),
                "confidence": max(0.0, s.confidence - n * t["objection_conf_penalty"]),
                "reason": f"{s.reason} [{n} objection(s) accepted: -{pen} score]".strip(),
            })
        out[d] = s
    return out


def evaluate(req: VerdictRequest, cfg: dict) -> Verdict:
    t = cfg["thresholds"]
    W = {d: float(cfg["weights"][req.profile.goal][d]) for d in DIMENSIONS}
    adj = _adjust(req, t)
    S = {d: adj[d].score for d in DIMENSIONS}
    conf = {d: adj[d].confidence for d in DIMENSIONS}
    # Abstained dimensions (no evidence ids) are unknown, not zero: drop them from the weighted sum (weights renormalised
    # to 100), from the floor and from "weakest". Their confidence of 0 still lowers overall confidence.
    S_raw = dict(S)
    absent = [d for d in DIMENSIONS if adj[d].abstained]
    if absent and len(absent) < len(DIMENSIONS):
        tot = sum(W[d] for d in DIMENSIONS if d not in absent)
        W = {d: 0.0 if d in absent else W[d] * 100.0 / tot for d in DIMENSIONS}
        S = {d: 5.0 if d in absent else S[d] for d in DIMENSIONS}  # weight 0 => no effect; 5 never breaches the floor
    g = req.gates
    hours = req.profile.total_hours
    gates, reasons, missing = {}, {}, []

    gates["evidence"] = "pass" if g.n_sources >= 3 and g.n_platforms >= 2 else "fail"
    if g.n_sources < 3:
        missing.append(f"need >=3 sources, have {g.n_sources}")
    if g.n_platforms < 2:
        missing.append(f"need >=2 platforms, have {g.n_platforms}")
    if missing:
        reasons["evidence"] = "; ".join(missing)
    gates["feasibility"] = "pass" if g.effort_hours <= hours else "fail"
    if gates["feasibility"] == "fail":
        gap = round(g.effort_hours - hours, 2)
        reasons["feasibility"] = f"effort {g.effort_hours:g}h exceeds available {hours:g}h by {gap:g}h"
    gates["risk"] = "fail" if g.risk_blocker else "pass"
    if g.risk_blocker:
        reasons["risk"] = f"risk blocker: {g.risk_blocker}"
    dup = bool(g.duplicate_product) and S_raw["differentiation"] < 3
    gates["duplicate"] = "fail" if dup else "pass"
    if dup:
        reasons["duplicate"] = f"duplicate of {g.duplicate_product} (differentiation {S_raw['differentiation']:g} < 3)"

    confidence = round(0.7 * sum(conf.values()) / len(conf) + 0.3 * min(1, g.n_sources / 5), 4)
    weakest = min(CORE, key=lambda d: S[d])
    v = Verdict(
        idea_id=req.idea_id, version=req.version, run_id=req.run_id, verdict="NO-GO",
        score=round(total_score(S, W), 2), confidence=confidence, gates=gates, gate_reasons=reasons,
        weights=W, thresholds=dict(t), scores=[adj[d] for d in DIMENSIONS],
        versions={"engine": cfg["versions"]["engine"], "rubrics": cfg["versions"].get("rubrics", "r1"),
                  "profile_weights": cfg["versions"]["profile_weights"]},
    )
    if gates["evidence"] == "fail":
        v.verdict, v.missing = "INSUFFICIENT_EVIDENCE", missing
        v.score = 0
        return v
    v.weakest_dimension = weakest
    if "fail" in (gates["feasibility"], gates["risk"], gates["duplicate"]):
        v.verdict = "NO-GO"
        if gates["feasibility"] == "fail":
            gap = g.effort_hours - hours
            v.what_would_make_go = [{"change": f"reduce scope by {gap:g} hours", "dimension": "feasibility",
                                     "from": g.effort_hours, "to": hours, "new_score": None,
                                     "new_verdict": "unknown", "stable": False}]
        return v
    n_scored = len(DIMENSIONS) - len(absent)
    min_dims = int(t.get("min_scored_dims", 4))
    if n_scored < min_dims:
        v.verdict, v.weakest_dimension = "INSUFFICIENT_EVIDENCE", None
        v.gate_reasons["scored_dimensions"] = f"only {n_scored} of {len(DIMENSIONS)} dimensions could be scored"
        v.missing = [f"only {n_scored} of {len(DIMENSIONS)} dimensions had evidence (need {min_dims}); abstained: {', '.join(absent)}"]
        return v
    if absent:
        v.gate_reasons["abstained"] = f"{', '.join(absent)} had no evidence and are excluded from the score (weights renormalised)"
    if confidence < t["min_confidence"]:
        v.verdict = "INSUFFICIENT_EVIDENCE"
        v.weakest_dimension = None
        v.gate_reasons["confidence"] = "confidence too low"
        v.missing = [f"confidence too low ({confidence} < {t['min_confidence']})"]
        return v
    v.verdict, _, _ = decide(S, W, t)
    sens = sensitivity(S, W, conf, t, v.verdict)
    v.sensitivity = sens
    v.stability = "BORDERLINE" if sens["flipped"] else "STABLE"
    if v.verdict != "GO":
        v.what_would_make_go = whatif_options(S, W, conf, t)
    return v
