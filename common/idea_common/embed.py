"""Dependency-free text embedding: feature hashing of unigrams+bigrams -> L2-normalised DIM vector.
ponytail: lexical hashing, not semantic; swap for a sentence-embedding model if retrieval eval plateaus."""
from __future__ import annotations

import hashlib
import math
import re

DIM = 256
_STOP = set("a an the of and or to in on for with is are was be it this that as at by from i you we they my your our".split())


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9][a-z0-9+#.\-]*", text.lower()) if t not in _STOP]


def embed(text: str) -> list[float]:
    toks = tokens(text)
    grams = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
    v = [0.0] * DIM
    for g in grams:
        h = int(hashlib.md5(g.encode()).hexdigest()[:8], 16)
        v[h % DIM] += 1.0 if (h >> 16) & 1 else -1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
