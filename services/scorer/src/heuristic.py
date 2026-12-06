"""Deterministic rubric-anchor scorer: features (+evidence) -> {score, confidence, evidence_ids, reason}.
Implements the rubrics/*.yaml anchors as step functions ("highest matching anchor wins").
Used as the stub hosted backend (offline tests/e2e) and by jobs/finetune as the 'heuristic' labeller.
NOTE: services/validators/src/anchors.py holds an identical copy of anchor_score (keep in sync).
Semantics: higher = better for the founder (competition 5 = open field, risk 5 = low risk)."""
from __future__ import annotations


def _g(f: dict, k: str, d=0.0) -> float:
    v = f.get(k)
    return d if v is None else float(v)


def anchor_score(dim: str, f: dict) -> int | None:
    """0-5 level from features alone; None when the needed features are unknown."""
    if dim == "demand_pain":
        cc, np_, ns, tg = _g(f, "complaint_count"), _g(f, "n_platforms"), _g(f, "n_sources"), _g(f, "trend_growth")
        if cc > 20 and np_ >= 3 and ns >= 8 and tg > 0.5:
            return 5
        if cc >= 11 and np_ >= 3 and tg >= 0.2:
            return 4
        if cc >= 6 and np_ >= 2 and tg >= 0:
            return 3
        return 2 if cc >= 3 else (1 if cc >= 1 else 0)
    if dim == "competition":
        n, funded = _g(f, "competitor_count"), f.get("funded_competitor_count")  # funding unknown (None) -> not a veto
        if n >= 15 and (funded is None or funded >= 3):
            return 0
        if n >= 10 or f.get("niche_label") == "saturated":
            return 1
        if n >= 6:
            return 2
        if n >= 3:
            return 3
        if n >= 1:
            return 4 if funded in (None, 0) else 3
        return 5 if _g(f, "n_sources") >= 3 else 4
    if dim == "differentiation":
        o, u, g = _g(f, "feature_overlap_pct", 50), _g(f, "n_unique_features"), _g(f, "gap_evidence_count")
        if o < 15 and u >= 3 and g >= 3:
            return 5
        if o <= 34 and u >= 2 and g >= 2:
            return 4
        if o <= 54 and u >= 1 and g >= 1:
            return 3
        if o >= 90 and u == 0:
            return 0
        return 1 if o >= 75 else 2
    if dim == "feasibility":
        if f.get("effort_hours") is None:
            return None
        r = _g(f, "effort_hours") / max(1.0, _g(f, "available_hours", 120))
        sm = _g(f, "skill_match", 0.5)
        for lvl, (rr, ss) in {5: (0.4, 0.85), 4: (0.6, 0.7), 3: (0.8, 0.5), 2: (1.0, 0.35), 1: (1.25, 0.2)}.items():
            if r <= rr and sm >= ss:
                return lvl
        return 0
    if dim == "risk":
        if f.get("risk_blocker"):
            return 0
        n = int(_g(f, "n_risk_flags", len(f.get("risk_flags") or [])))
        if _g(f, "high_severity_flags") >= 1:
            return 1
        return 2 if n >= 3 else {2: 3, 1: 4, 0: 5}[n]
    if dim == "learning":
        if f.get("n_new_skills") is None:
            return None
        nn, im = _g(f, "n_new_skills"), _g(f, "interest_match")
        if nn >= 3 and im >= 0.7:
            return 5
        if nn >= 2 and im >= 0.5:
            return 4
        if nn >= 1 and im >= 0.3:
            return 3
        if nn >= 1 or im >= 0.3:
            return 2
        return 1 if im >= 0.1 else 0
    raise ValueError(dim)


def heuristic(dimension: str, evidence: list[dict], features: dict, profile: dict | None = None) -> dict:
    ids = [e["evidence_id"] for e in evidence]
    if not ids:
        return {"score": 0.0, "confidence": 0.0, "evidence_ids": [], "reason": "no evidence"}
    f = dict(features)
    f.setdefault("complaint_count", sum(e.get("kind") == "complaint" for e in evidence))
    f.setdefault("n_platforms", len({e.get("source") for e in evidence}))
    f.setdefault("n_sources", len({e.get("url") for e in evidence}))
    f.setdefault("competitor_count", sum(e.get("kind") == "product" for e in evidence))
    if profile and "available_hours" not in f:
        f["available_hours"] = profile.get("hours_per_week", 10) * profile.get("weeks_available", 12) * max(1, profile.get("team_size", 1))
    s = anchor_score(dimension, f)
    if s is None:
        return {"score": 2.5, "confidence": 0.2, "evidence_ids": ids[:2], "reason": "heuristic: key features unknown"}
    # evidence of the right kind is cited first
    pref = {"demand_pain": "complaint", "competition": "product", "differentiation": "product"}.get(dimension)
    ordered = sorted(ids, key=lambda i: next((e.get("kind") != pref for e in evidence if e["evidence_id"] == i), 1))
    return {"score": float(s), "confidence": round(min(0.9, 0.3 + 0.1 * len(ids)), 2), "evidence_ids": ordered[:4],
            "reason": f"heuristic: rubric anchor {s} from features"}
