"""Niche analysis: embed -> k-means -> TF-IDF names -> monthly series -> trend label -> gaps.

Label rule (constants below, deterministic):
  slope  = OLS slope of monthly `mentions` over the last 12 months of data, divided by the mean (relative growth/month).
  saturated = product cards in niche >= SAT_PRODUCTS and slope <= FLAT_SLOPE   (crowded and not growing)
  rising    = slope > FLAT_SLOPE                                                (growing, crowded or not)
  flat      = everything else
Gap = complaint card whose max cosine similarity to every product card is < GAP_SIM.
"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

from idea_common.embed import embed, tokens

SAT_PRODUCTS = 15
FLAT_SLOPE = 0.02
GAP_SIM = 0.30
MAX_GAPS_PER_NICHE = 10
WINDOW = 12
_NOISE = {"app", "tool", "use", "using", "new", "like", "just", "can", "get", "one", "make", "also", "not", "into", "your", "all", "has", "have", "but", "when", "each", "every"}


def card_text(c: dict) -> str:
    return f"{c['name']}. {c.get('summary','')} {c.get('problem','')} {(c.get('text') or '')[:500]}"


def kmeans(x: np.ndarray, k: int, iters: int = 25) -> np.ndarray:
    """Deterministic: farthest-point init from row 0, then Lloyd. Returns labels."""
    cent = [x[0]]
    for _ in range(k - 1):
        d = np.min([1 - x @ c for c in cent], axis=0)
        cent.append(x[int(np.argmax(d))])
    cent = np.array(cent)
    labels = np.zeros(len(x), dtype=int)
    for _ in range(iters):
        new = np.argmax(x @ cent.T, axis=1)  # unit vectors: max dot == nearest
        if np.array_equal(new, labels) and _ > 0:
            break
        labels = new
        for j in range(k):
            m = x[labels == j]
            if len(m):
                v = m.mean(axis=0)
                cent[j] = v / (np.linalg.norm(v) or 1.0)
    return labels


def top_terms(groups: list[list[dict]], n: int = 5) -> list[list[str]]:
    """TF-IDF with each cluster as one document."""
    tfs = [Counter(t for c in g for t in {w.strip('.-') for w in tokens(card_text(c))} if len(t) > 2 and t not in _NOISE) for g in groups]
    df = Counter(t for tf in tfs for t in tf)
    out = []
    for tf in tfs:
        sc = {t: f * math.log((1 + len(groups)) / (1 + df[t])) + 1e-9 * f for t, f in tf.items()}
        out.append([t for t, _ in sorted(sc.items(), key=lambda kv: (-kv[1], kv[0]))[:n]])
    return out


def months_between(a: str, b: str) -> list[str]:
    y, m = int(a[:4]), int(a[5:7])
    out = []
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def monthly(cards: list[dict], first: str, last: str) -> list[dict]:
    mention, launch = Counter(), Counter()
    for c in cards:
        mo = (c.get("published_at") or "")[:7]
        if len(mo) == 7:
            mention[mo] += 1
            launch[mo] += c.get("kind", "product") == "product"
    return [{"month": m, "launches": launch[m], "mentions": mention[m]} for m in months_between(first, last)]


def trend_slope(series: list[dict]) -> float:
    ys = [m["mentions"] for m in series[-WINDOW:]]
    if len(ys) < 2 or not sum(ys):
        return 0.0
    xs = range(len(ys))
    mx, my = sum(xs) / len(ys), sum(ys) / len(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return round(slope / my, 4)


def label(slope: float, n_products: int) -> str:
    if n_products >= SAT_PRODUCTS and slope <= FLAT_SLOPE:
        return "saturated"
    return "rising" if slope > FLAT_SLOPE else "flat"


def analyze(cards: list[dict]) -> list[dict]:
    if not cards:
        return []
    x = np.array([embed(card_text(c)) for c in cards])
    k = min(len(cards), max(12, min(20, round(math.sqrt(len(cards) / 2)))))
    labels = kmeans(x, k)
    idx = [[i for i in range(len(cards)) if labels[i] == j] for j in range(k)]
    idx = sorted((g for g in idx if g), key=lambda g: (-len(g), g[0]))
    groups = [[cards[i] for i in g] for g in idx]
    terms = top_terms(groups)
    dates = sorted((c["published_at"][:7] for c in cards if (c.get("published_at") or "")[:7:] and len(c["published_at"]) >= 7))
    first, last = (dates[0], dates[-1]) if dates else ("1970-01", "1970-01")

    prod = [i for i, c in enumerate(cards) if c.get("kind", "product") == "product"]
    sims = x @ x[prod].T if prod else None  # card x product similarity
    niches = []
    for n, (g, grp, tm) in enumerate(zip(idx, groups, terms)):
        tags = Counter(t for c in grp for t in c.get("niche_tags", []))
        dominant = tags.most_common(1)[0][0] if tags else ""
        series = monthly(grp, first, last)
        slope = trend_slope(series)
        n_prod = sum(c.get("kind", "product") == "product" for c in grp)
        name = " / ".join(p for p in (dominant, ", ".join(tm[:3])) if p)
        niche_id = f"niche-{n + 1}"
        gaps = []
        for i in g:
            c = cards[i]
            if c.get("kind") != "complaint":
                continue
            s = sims[i].copy() if sims is not None else np.zeros(1)
            if sims is not None:
                s[[j for j, p in enumerate(prod) if p == i]] = -1  # a card is not its own competitor
            best = float(s.max())
            if best < GAP_SIM:
                gaps.append((best, {"gap": c["name"], "niche": name, "evidence_ids": [f"{c['id']}#c0"]}))
        gaps = [d for _, d in sorted(gaps, key=lambda t: t[0])[:MAX_GAPS_PER_NICHE]]
        niches.append({"id": niche_id, "name": name, "size": len(g), "trend_slope": slope,
                       "label": label(slope, n_prod), "top_terms": tm, "monthly": series, "gaps": gaps})
    return niches
