"""Niche analysis: embed(+tag features) -> k-means -> named niches -> monthly series -> trend label -> gaps.

Naming: "<Top tags>: <distinctive terms>", e.g. "Developer tools: testing, ci". Tags = the 1-2 niche_tags most over-represented
in the cluster vs the corpus (lift); terms = alphabetic words (URL/markup fragments removed) ranked by cluster share x log-lift.
k = clamp(n_cards // 250, 4, 12) so niches are not tiny.

Label rule (deterministic, uses the monthly `mentions` series):
  1. Drop the last month (partial) and take the last WINDOW=12 months.
  2. share_t = niche mentions / all-corpus mentions in month t  (removes the corpus-wide growth of the crawl itself).
  3. slope = OLS slope of share over the window / mean(share)   = relative gain or loss of attention per month.
  rising    = slope >  +TREND_SLOPE (0.015)  gaining share
  saturated = slope <= -TREND_SLOPE and the niche has >= median products per niche   crowded and losing attention
              (also: slope within +-TREND_SLOPE and products >= 2x median: crowded and stalled)
  flat      = everything else
Gap = complaint card whose max cosine similarity to every product card is < GAP_SIM (feeds ideation).
"""
from __future__ import annotations

import math
import re
import statistics
from collections import Counter

import numpy as np

from idea_common.embed import embed, tokens

TREND_SLOPE = 0.015
CROWDED_X = 2.0
GAP_SIM = 0.30
MAX_GAPS_PER_NICHE = 10
WINDOW = 12
TAG_W = 1.5  # weight of the multi-hot tag block relative to the unit text embedding
TAG_LABEL = {"devtools": "Developer tools", "productivity": "Productivity", "ai": "AI", "hr": "HR", "realestate": "Real estate", "ecommerce": "E-commerce",
             "fintech": "Fintech"}
_NOISE = set("""app apps tool tools use used using new like just can get one make made also not into your all has have but when each
every more most than then them they their there these those what which will would could should about over some such very much many
only other our out its been being were was are and for with that this from you its how why who any too out via per etc open source
free build built building based help helps helping simple easy fast best need needs want data users user work works working
https http www com org html github hackernews yc show hn ask launch platform product products company software""".split())
_WORD = re.compile(r"^[a-z][a-z\-]{2,}$")


def card_text(c: dict) -> str:
    return f"{c['name']}. {c.get('summary','')} {c.get('problem','')} {(c.get('text') or '')[:500]}"


def _words(c: dict) -> set[str]:
    t = re.sub(r"https?://\S+|<[^>]+>|\S+@\S+|[`*_#\[\]()]", " ", card_text(c))
    return {w for w in tokens(t) if _WORD.match(w) and w not in _NOISE and len(w) > 3 and not w.startswith("-") and not w.endswith("-")}


def kmeans(x: np.ndarray, k: int, iters: int = 30) -> np.ndarray:
    """Deterministic: seeded k-means++ init, Lloyd, then clusters smaller than len(x)//(4k) are merged into the nearest one."""
    rng = np.random.default_rng(0)
    cent = [x[rng.integers(len(x))]]
    for _ in range(k - 1):
        d = np.min([1 - x @ c for c in cent], axis=0).clip(0) ** 2
        cent.append(x[rng.choice(len(x), p=d / d.sum())] if d.sum() else x[0])
    cent = np.array(cent)
    labels = np.full(len(x), -1)
    for i in range(iters):
        new = np.argmax(x @ cent.T, axis=1)  # unit vectors: max dot == nearest
        if np.array_equal(new, labels):
            break
        labels = new
        for j in range(k):
            m = x[labels == j]
            if len(m):
                v = m.mean(axis=0)
                cent[j] = v / (np.linalg.norm(v) or 1.0)
    for _ in range(k):  # merge tiny clusters
        sizes = np.bincount(labels, minlength=k)
        tiny = [j for j in range(k) if 0 < sizes[j] < len(x) // (4 * k)]
        if not tiny:
            break
        j = min(tiny, key=lambda j: sizes[j])
        sc = x @ cent.T
        sc[:, j] = -9
        sc[:, sizes == 0] = -9
        labels[labels == j] = np.argmax(sc[labels == j], axis=1)
    return labels


def names_and_terms(groups: list[list[dict]], corpus: list[dict], n_terms: int = 5) -> list[tuple[str, list[str]]]:
    """Per cluster: (name, terms). Lift-based: share in cluster x log(share in cluster / share in corpus)."""
    N = len(corpus)
    all_df = Counter(w for c in corpus for w in _words(c))
    tag_df = Counter(t for c in corpus for t in set(c.get("niche_tags", [])))
    out = []
    for g in groups:
        df = Counter(w for c in g for w in _words(c))
        sc = {}
        for w, f in df.items():
            p, q = f / len(g), all_df[w] / N
            if f >= 2 and p >= 0.03 and p > q:
                sc[w] = p * math.log(p / q)
        terms = [w for w, _ in sorted(sc.items(), key=lambda kv: (-kv[1], kv[0]))[:n_terms]]
        tags = Counter(t for c in g for t in set(c.get("niche_tags", [])))
        lift = {t: (f / len(g)) ** 2 / (tag_df[t] / N) for t, f in tags.items() if f / len(g) >= 0.15}
        top = [t for t, _ in sorted(lift.items(), key=lambda kv: (-kv[1], kv[0]))[:2]]
        label = " & ".join(TAG_LABEL.get(t, t.capitalize()) for t in top) or "General"
        out.append((f"{label}: {', '.join(terms[:3])}" if terms else label, terms))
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


def trend_slope(series: list[dict], total: list[dict] | None = None) -> float:
    """Relative monthly change of the niche's share of all mentions over the last WINDOW complete months.
    Without `total`, falls back to the raw series (no partial-month drop)."""
    if total is not None:
        series, total = series[:-1][-WINDOW:], total[:-1][-WINDOW:]  # last month is partial
        ys = [m["mentions"] / max(1, t["mentions"]) for m, t in zip(series, total)]
    else:
        ys = [m["mentions"] for m in series[-WINDOW:]]
    if len(ys) < 2 or not sum(ys):
        return 0.0
    xs = range(len(ys))
    mx, my = sum(xs) / len(ys), sum(ys) / len(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return round(slope / my, 4)


def label(slope: float, n_products: int, median_products: float) -> str:
    crowded = n_products >= median_products
    if slope > TREND_SLOPE:
        return "rising"
    if slope <= -TREND_SLOPE and crowded:
        return "saturated"
    if abs(slope) < TREND_SLOPE and n_products >= CROWDED_X * median_products:
        return "saturated"
    return "flat"


def analyze(cards: list[dict]) -> list[dict]:
    if not cards:
        return []
    tagset = sorted({t for c in cards for t in c.get("niche_tags", [])})
    tag_ix = {t: i for i, t in enumerate(tagset)}
    xt = np.array([embed(card_text(c)) for c in cards])  # text-only vectors (also used for gap similarity)
    x = np.hstack([xt, np.zeros((len(cards), len(tagset)))])
    for i, c in enumerate(cards):
        for t in c.get("niche_tags", []):
            x[i, xt.shape[1] + tag_ix[t]] = TAG_W / max(1, len(c["niche_tags"])) ** 0.5
    x /= np.linalg.norm(x, axis=1, keepdims=True).clip(1e-9)
    k = max(1, min(len(cards), max(4, min(12, len(cards) // 250))))
    labels = kmeans(x, k)
    idx = [[i for i in range(len(cards)) if labels[i] == j] for j in range(k)]
    idx = sorted((g for g in idx if g), key=lambda g: (-len(g), g[0]))
    groups = [[cards[i] for i in g] for g in idx]
    named = names_and_terms(groups, cards)
    dates = sorted(c["published_at"][:7] for c in cards if len(c.get("published_at") or "") >= 7)
    first, last = (dates[0], dates[-1]) if dates else ("1970-01", "1970-01")
    total = monthly(cards, first, last)

    prod = [i for i, c in enumerate(cards) if c.get("kind", "product") == "product"]
    sims = xt @ xt[prod].T if prod else None  # card x product similarity
    n_prods = [sum(c.get("kind", "product") == "product" for c in grp) for grp in groups]
    med = statistics.median(n_prods)
    niches = []
    for n, (g, grp, (name, tm)) in enumerate(zip(idx, groups, named)):
        series = monthly(grp, first, last)
        slope = trend_slope(series, total)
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
        niches.append({"id": f"niche-{n + 1}", "name": name, "size": len(g), "trend_slope": slope,
                       "label": label(slope, n_prods[n], med), "top_terms": tm or [name], "monthly": series, "gaps": gaps})
    return niches
