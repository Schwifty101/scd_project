"""Features computed in code (never by the scorer model). Inputs: idea text, evidence, niches, profile."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from idea_common import llm
from idea_common.embed import cosine, embed, tokens
from idea_common.schemas import Evidence, Profile

COMPETITOR_SIM = 0.15  # cosine(idea, product quote) above which a product card counts as a competitor
DUPLICATE_SIM = 0.6    # ... above which it is a same-core-features duplicate

# keyword -> (extra hours, skill guess). ponytail: keyword heuristic, LLM estimate is averaged in
EFFORT_KW = {
    "mobile app": (80, "mobile"), "ios": (80, "mobile"), "android": (80, "mobile"),
    "marketplace": (100, "backend"), "payment": (40, "backend"), "real-time": (40, "backend"), "realtime": (40, "backend"),
    "machine learning": (60, "ml"), "train": (60, "ml"), "fine-tune": (60, "ml"), "llm": (30, "ml"), "model": (30, "ml"),
    "chrome extension": (-20, "javascript"), "browser extension": (-20, "javascript"), "cli": (-30, "python"),
    "dashboard": (20, "frontend"), "scraper": (20, "python"), "scrape": (20, "python"), "api": (20, "backend"),
    "integration": (20, "backend"), "web app": (40, "frontend"), "website": (30, "frontend"), "bot": (20, "python"),
}
GPU_KW = ("train", "fine-tune", "machine learning", "vision", "llm", "model")
RISK_KW = {
    "medical advice": ("diagnos", "medical", "symptom", "prescri"), "payments/PCI": ("payment", "credit card", "checkout", "billing"),
    "children's data": ("child", "kids", "minor", "under 13", "students under"), "scraping ToS": ("scrap", "crawl"),
    "face recognition": ("face recogn", "facial", "biometric"), "firearms": ("firearm", "gun ", "weapon"),
    "financial advice": ("investment advice", "trading signal", "stock tips"), "gambling": ("gambl", "betting"),
}
HIGH_SEVERITY = {"medical advice", "children's data", "face recognition", "firearms"}
BLOCKER_KW = ("child sexual", "malware", "ransomware", "stalk", "deepfake porn", "launder", "illegal", "firearm sale", "weapon sale")


def _ct(text: str) -> set[str]:
    return {t[:-1] if t.endswith("s") and len(t) > 4 else t for t in tokens(text) if len(t) >= 4}


def relevant(idea: str, evidence: list[Evidence]) -> list[Evidence]:
    """kb search always returns top-k, even for nonsense. Keep evidence sharing >=2 content words with the idea
    (>=1 for very short ideas) so thin-evidence ideas really end up with no evidence. ponytail: lexical overlap proxy."""
    it = _ct(idea)
    need = 1 if len(it) <= 4 else 2
    return [e for e in evidence if len(it & _ct(e.quote)) >= need]


def _kw(text: str, kw: str) -> bool:
    return kw in text.lower()


def risk_flags(idea: str) -> list[str]:
    return [name for name, kws in RISK_KW.items() if any(_kw(idea, k) for k in kws)]


def risk_blocker(idea: str) -> str | None:
    return next((f"hard blocker: '{k}'" for k in BLOCKER_KW if _kw(idea, k)), None)


def heuristic_effort(idea: str) -> tuple[float, list[str]]:
    hours, skills = 60.0, []
    for kw, (h, s) in EFFORT_KW.items():
        if _kw(idea, kw):
            hours += h
            if s not in skills:
                skills.append(s)
    return max(10.0, hours), skills or ["python"]


def estimate_effort(idea: str, run_id: str) -> dict:
    """Heuristic + LLM estimate averaged. Stub LLM returns the heuristic so tests stay deterministic."""
    h, skills = heuristic_effort(idea)
    stub = {"effort_hours": h, "required_skills": skills}
    try:
        out = llm.extract_json(llm.complete(
            "Estimate build effort for a solo student MVP. Reply JSON only: {\"effort_hours\": number, \"required_skills\": [str]}",
            f"IDEA: {idea}", run_id=run_id, agent="validators.features", max_tokens=150, stub=stub))
        lh = float(out["effort_hours"])
        sk = [str(s).lower() for s in out.get("required_skills", [])] or skills
    except Exception:  # noqa: BLE001  LLM down/garbled -> heuristic only
        lh, sk = h, skills
    return {"effort_hours": round((h + lh) / 2, 1), "heuristic_hours": h, "llm_hours": lh, "required_skills": sk,
            "scope_spread": round(max(h, lh) / max(1.0, min(h, lh)), 2)}


# required-skill tag -> user skill words that satisfy it (react/node count as javascript, etc.)
SKILL_ALIAS = {
    "javascript": ("javascript", "typescript", "react", "node", "vue", "angular"),
}


def skill_match(required: list[str], have: list[str]) -> float | None:
    if not have:
        return None
    hv = " ".join(have).lower()
    return round(sum(any(a in hv for a in SKILL_ALIAS.get(r.lower(), (r.lower(),))) for r in required) / len(required), 2) if required else 0.5


def compute_fit(idea: str, compute: str) -> float:
    if not any(_kw(idea, k) for k in GPU_KW):
        return 1.0
    return {"laptop": 0.3, "free_gpu": 0.7, "paid": 1.0}.get(compute, 0.5)


def _name(quote: str) -> str:
    return re.split(r"[:\-–\n.]", quote, maxsplit=1)[0].strip()[:60]  # ponytail: Evidence has no card name; quote prefix


def competition(idea: str, evidence: list[Evidence]) -> dict:
    iv, cards = embed(idea), {}
    for e in evidence:
        if e.kind == "product":
            cards[e.card_id] = (max(cards.get(e.card_id, (0.0, ""))[0], cosine(iv, embed(e.quote))), _name(e.quote))
    comps = [c for c, (s, _) in cards.items() if s >= COMPETITOR_SIM]
    best = max(cards.values(), default=(0.0, ""), key=lambda v: v[0])
    dup = best[1] if best[0] >= DUPLICATE_SIM else None
    return {"product_count": len(cards), "competitor_count": len(comps), "max_similarity": round(best[0], 3),
            "duplicate_product": dup}


def trend(idea: str, niches: list[dict], evidence: list[Evidence], now: datetime | None = None) -> float | None:
    """Relative monthly growth in [-1,1] from the best-matching niche series; else recent-vs-older evidence share."""
    iv, best, bs = embed(idea), None, 0.05
    for n in niches:
        s = cosine(iv, embed(f"{n.get('name', '')} {' '.join(n.get('top_terms', []))}"))
        if s > bs and len(n.get("monthly", [])) >= 3:
            best, bs = n, s
    if best:
        y = [m.get("mentions", 0) + m.get("launches", 0) for m in best["monthly"]]
        xs = range(len(y))
        mx, my = sum(xs) / len(y), sum(y) / len(y)
        den = sum((x - mx) ** 2 for x in xs) or 1
        slope = sum((x - mx) * (v - my) for x, v in zip(xs, y)) / den
        return round(max(-1.0, min(1.0, slope / (my or 1))), 3)
    now = now or datetime.now(timezone.utc)
    dates = []
    for e in evidence:
        try:
            d = datetime.fromisoformat((e.published_at or "")[:10]).replace(tzinfo=timezone.utc)
            dates.append(d)
        except ValueError:
            pass
    if len(dates) < 4:
        return None
    recent = sum(d >= now - timedelta(days=180) for d in dates)
    return round((recent - (len(dates) - recent)) / len(dates), 3)


def compute_features(idea: str, profile: Profile, evidence: list[Evidence], niches: list[dict], run_id: str = "") -> dict:
    eff = estimate_effort(idea, run_id)
    comp = competition(idea, evidence)
    sm = skill_match(eff["required_skills"], profile.skills)
    flags = risk_flags(idea)
    itoks = set(tokens(idea))
    ints = [i for i in profile.interests if i]
    complaints = len({e.card_id for e in evidence if e.kind == "complaint"})
    f = {
        "n_sources": len({e.url for e in evidence}), "n_platforms": len({e.source for e in evidence}),
        "evidence_count": len(evidence),
        "complaint_count": len({e.card_id for e in evidence if e.kind == "complaint"}),
        **comp, "trend_growth": trend(idea, niches, evidence),
        **eff, "skill_match": sm, "available_hours": profile.total_hours,
        "compute_fit": compute_fit(idea, profile.compute),
        "risk_flags": flags, "n_risk_flags": len(flags), "high_severity_flags": len([x for x in flags if x in HIGH_SEVERITY]),
        "risk_blocker": risk_blocker(idea),
        # rubric-named proxies. ponytail: overlap/unique-feature counts are embedding proxies, not feature-level diffs
        "feature_overlap_pct": min(100, round(150 * comp["max_similarity"])),
        "n_unique_features": round(3 * (1 - min(1.0, 1.5 * comp["max_similarity"]))), "gap_evidence_count": complaints,
        "n_new_skills": None if sm is None else round(len(eff["required_skills"]) * (1 - sm)),
        "interest_match": round(sum(any(t in itoks for t in tokens(i)) for i in ints) / len(ints), 2) if ints else 0.0,
    }
    return json.loads(json.dumps(f))  # plain JSON types only
