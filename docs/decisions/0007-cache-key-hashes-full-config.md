# 0007: The verdict cache key hashes the whole verdict config

Status: Accepted (engine m11@v2)

Context: The gateway caches results by hash(idea text, profile fields, rubric version, config version). The config
version was only the label string `versions.engine`. While tuning thresholds and weights we edited `config/verdict.yaml`
without bumping that label, so the cache kept serving verdicts computed under the old thresholds (`X-Cache: HIT` with a
stale score). Nothing in the key changed, so nothing invalidated.

Decision: the key includes a hash of the entire verdict config (weights, thresholds, versions), not
just the label. We also bumped the engine label to `m11@v2` for the abstained-dimension change (ADR 0006).

Why: a human-maintained version label will be forgotten; a content hash cannot be. Any threshold or weight edit now misses
the cache automatically, which keeps ADR 0003 true: same input + same config => same verdict, different config => recomputed.

Consequences: the key is `engine label + sha256(sorted-key JSON of the parsed config)[:16]` (`services/gateway/src/services/cache.py`), so comments and key order do not matter but any parsed value change does. Each such change costs one recompute, far cheaper than a wrong verdict.
