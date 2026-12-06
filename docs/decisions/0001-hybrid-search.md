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
vector 0.25.

## Why
Measured on the hand-written fixture corpus (66 cards, 5 sources) with 26 hand-written queries (`eval/retrieval_queries.jsonl`,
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
The fixture queries lean lexical, so keyword's lead is probably overstated; on `data/cards_snapshot.jsonl` (not present
when this was written) rerun `PYTHONPATH=services/kb .venv/bin/python eval/retrieval/harness.py --snapshot`.
CI gate: `eval/retrieval/test_retrieval.py` fails if hybrid recall@5 < 0.80 or MRR < 0.90 (`baseline.json`, measured minus margin).

## Cost
~1 extra index (HNSW) and a 256-float column per chunk; two queries per search plus Python-side fusion (still one DB round
trip each, ~ms on this corpus). Redis caches responses keyed on query, filters and card count. Hybrid is below keyword-only
by ~0.05 recall@5 on the fixture; accepted to keep the semantic upgrade path.

## AI use
Claude (Claude Code) drafted the schema, fusion/rerank code and test corpus; queries and relevance rules were written to
paraphrase topics rather than copy card text, and all numbers above come from running the harness, not from the model.
