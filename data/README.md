# data/cards_snapshot.jsonl

One `idea_common.schemas.Card` per line, built by `python jobs/ingestion/build_snapshot.py` (starts `services/tools` locally and
fetches through it, honouring `config/sources.yaml` allow-list and rate limits). Load into the KB with
`KB_URL=... python jobs/ingestion/load_snapshot.py`. Rerunning loads the existing file first and dedupes by card id and content hash.

Fetched: 2026-12-06. Public text + URL only (no usernames or other personal data). Text truncated to 600 chars.

| source | cards | origin | terms |
|---|---|---|---|
| hackernews | 1320 (519 complaint, 696 product, 105 discussion) | Algolia HN Search API, 24 monthly windows, ~55 cards/month | HN API is public; content belongs to posters; used for research |
| yc | 898 | yc-oss.github.io/api/companies/all.json (most recently launched first) | public YC directory mirror |
| github | 1080 | GitHub REST search/repositories, repos created in last 24 months | GitHub REST API ToS; unauthenticated |
| reddit, producthunt | 0 | connectors need credentials (`REDDIT_CLIENT_ID/SECRET`, `PRODUCTHUNT_TOKEN`) | not used |

Total 3298 cards, ~3.4 MB, HN published_at covers 2024-12 .. 2026-12 (25 months). Niche tags are a keyword heuristic.
HN queries: "I wish there was", "frustrated with", "Ask HN: is there a tool", "alternative to", "Show HN", plus niche-keyword Show/Ask HN queries.
