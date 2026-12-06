# 0001 Hybrid search in the knowledge base (M6)

## Status
Accepted (2026-12-06). Revisit when the embedding model changes.

## Context
The KB must return evidence chunks for free-text queries (idea text, niche names, product names). Embeddings are the
dependency-free 256-dim feature hash in `idea_common.embed` (lexical, not semantic). Postgres is already required.

## Options
1. Vector only (pgvector cosine).
2. Keyword only (Postgres `tsvector` + GIN, `ts_rank_cd`).
3. Hybrid: both retrievers (top 50 each), reciprocal-rank fusion, then a simple reranker
   (query-term overlap in name/summary, recency boost, exact product-name match).

## Decision
Option 3, one code path, pgvector for the vector side (`vector(256)`, HNSW cosine index). `pgserver` (tests/CI) bundles
pgvector 0.6.2 and the prod image is `pgvector/pgvector:pg16`, so no `REAL[]` fallback is needed. RRF weights: keyword 1.0,
vector 0.1 (was 0.25; see Update).

## Why
Measured on the hand-written fixture corpus (66 cards, 5 sources) with 26 hand-written queries (`eval/retrieval/queries_fixture.jsonl`,
relevance = keyword rule over the card text; harness `eval/retrieval/harness.py`):

| mode | recall@5 | MRR |
|---|---|---|
| vector only | 0.583 | 0.746 |
| keyword only | 0.878 | 0.981 |
| hybrid + rerank (vector weight 0.25) | 0.833 | 0.942 |

Sweeping the vector weight in RRF (0 / 0.25 / 0.5 / 1.0) gave hybrid recall@5 0.891 / 0.833 / 0.821 / 0.801. Honest reading:
hashing embeddings add noise, not semantics, so keyword search is the strongest signal today and equal-weight fusion is
worse than keyword alone. The vector leg is kept at low weight because it still returns hits when the keyword query
matches nothing (paraphrases with no shared stems), and it becomes useful once a real sentence-embedding model replaces
the hash. The rerank step matters mainly for exact product-name queries (`StreakLoop`, `KubeTrim`), which it ranks first.
The fixture queries lean lexical, so keyword's lead there is probably overstated; see the snapshot results below.
CI gates (`eval/retrieval/test_retrieval.py`, thresholds in `baseline.json` = measured minus margin): fixture and snapshot.

## Update: real snapshot (3298 cards, 2026-12-06)
The first fixture-era queries scored hybrid recall@5 0.153 / MRR 0.242 on the snapshot, with only 17/26 scoreable: they were
written for the fixture, not this data, so that number measured the queries, not the search. Replaced by 30 new
hand-written, paraphrased queries (`eval/retrieval_queries.jsonl`, 1-3 labelled card ids each, a few with source/date
filters; 21 `train`, 9 `heldout` that were never used to choose parameters). Labels list only cards I found, so recall is
a slight underestimate for category queries.

Problem found: the keyword leg OR-ed all query words and ranked with `ts_rank_cd`, so generic words ("AI", "agents",
"phone") drowned the distinctive ones. Fix (in `core._keyword`): rank OR-matched chunks by IDF-weighted term coverage,
with a bonus when the term is in the card's name/summary. Weights were swept on `train` only
(vector 0..0.25, overlap 0..0.5, head 0.5..2: differences within noise, 1-2 queries), then a mid-grid setting was picked
(vector 0.1, overlap 0.1, head 1.0). Chunks are already deduped to one per card at the end of `ranked`.

| snapshot, hybrid unless noted | recall@5 | MRR |
|---|---|---|
| vector only (all 30) | 0.111 | 0.106 |
| keyword, old ts_rank_cd (all 30) | 0.572 | 0.513 |
| hybrid, old code (all 30) | 0.572 | 0.577 |
| keyword, IDF (all 30) | 0.756 | 0.739 |
| **hybrid, new (all 30)** | **0.756** | **0.723** |
| hybrid new, train (21) | 0.651 | 0.652 |
| hybrid new, held-out (9) | 1.000 | 0.889 |
| hybrid old, held-out (9) | 0.778 | 0.744 |

Fixture, new code: vector 0.583/0.746, keyword 0.891/0.942, hybrid 0.865/0.967 (was 0.833/0.942).

Honest reading: the held-out set is only 9 queries and mostly easy named-product queries (held-out beats train), so treat
~0.75 as the real figure. Remaining misses are synonym gaps ("phone" vs "voice agent", "k8s" vs "kubernetes", "recruiting"
vs "ATS"). The hashing embedding is the bottleneck for those: vector-only recall@5 is 0.11 on the snapshot, barely above
noise, so fusion cannot recover them and even a 0.1 weight slightly lowers MRR versus keyword alone (0.723 vs 0.739).
A real sentence-embedding model is the next step, not more weight tuning. Not tried: tsvector `simple` config, synonym
expansion (would overfit to my queries).

## Cost
~1 extra index (HNSW) and a 256-float column per chunk; two queries per search plus Python-side fusion (still one DB round
trip each, ~ms on this corpus). The keyword leg adds one count scan per search for IDFs. Redis caches responses keyed on query, filters and card count. Hybrid is at or slightly below keyword-only
(0.02-0.03 recall@5 on the fixture, ~0.016 MRR on the snapshot); accepted to keep the semantic upgrade path.

## AI use
Claude (Claude Code) drafted the schema, fusion/rerank code and test corpus; queries and relevance rules were written to
paraphrase topics rather than copy card text, and all numbers above come from running the harness, not from the model.
