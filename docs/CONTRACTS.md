# Build contracts (read before touching code)

Goal: CS4032 Idea Generator w/ Go/No-Go. Simple > clever. One FastAPI container per module. Python 3.12.
Use `.venv/bin/python` (already has fastapi, pydantic, httpx, pytest, ruff, respx, redis, psycopg, pyyaml, prometheus-client; `idea_common` installed editable).
Add only what you need; list service deps (pinned) in `services/<svc>/requirements.txt`.

## Rules for every agent
- Touch ONLY your own directories (listed in your task). Do NOT run `git add/commit` — the lead commits.
- Shared code: `common/idea_common/{schemas,llm,trace,svc,embed}.py`. Reuse. Need a schema change? Add a field with a default; never rename/remove. Tell the lead in your final report.
- Every service: `make_app(title, ready)` from `idea_common.svc` gives `/health` `/ready`. Entry `services/<svc>/src/main.py` exposing `app`. Listens on 8000.
- Service URLs come from env via `idea_common.svc.url("KB_URL")`; never hard-code localhost.
- Validate input/output with pydantic. Emit traces with `idea_common.trace.emit(run_id, agent, kind, ...)`.
- No secrets in code. Env: `ANTHROPIC_API_KEY`, `LLM_BACKEND` (stub = deterministic offline; every agent MUST work with `LLM_BACKEND=stub`, so pass a sensible `stub=` to `llm.complete`).
- Tests: pytest in `services/<svc>/tests/`. Run as `cd services/<svc> && PYTHONPATH=. ../../.venv/bin/python -m pytest -q` (each service has its own `src` pkg, so never run two services' tests in one pytest session). Add `ponytail:` comments for deliberate shortcuts.
- Tests must cover required behaviours listed in your task. Run them; report real output. Don't claim done unless green.
- Docker daemon may be off: don't depend on it. Dockerfiles are written by the platform agent (context = repo root, uses `services/<svc>/requirements.txt` and `services/<svc>/src`).

## Services (k8s Service name = dir name, port 8000)
| dir | module | key endpoints |
|---|---|---|
| gateway | M1+M2 | public API (guide s3), auth, DB (Postgres), Redis cache, SSE proxy, `/metrics` |
| ui | M1 | static nginx; `/config.js` generated from env `API_URL` at start; proxies `/api/` -> gateway |
| orchestrator | M3 | `POST /runs`, `GET /runs/{id}`, `GET /runs/{id}/events` (SSE), `POST /runs/{id}/answer`, `POST /runs/{id}/approve`, `POST /whatif`, `POST /challenge` |
| scouts | M4 | `POST /scout {source,query,limit}`; CLI `python -m src.cli --source hn` (CronJob) |
| tools | M5 | `POST /fetch`, `GET /stats` |
| kb | M6 | `POST /ingest`, `POST /search`, `GET /cards/{id}`, `GET /cards/export?offset&limit`, `GET /stats`, `GET /niches`, `POST /niches/replace` |
| analyst | M7 | `POST /analyze`, `GET /niches`, `GET /gaps?niche=` |
| ideation | M8 | `POST /ideas`, `POST /skeptic` |
| validators | M9 | `POST /validate` |
| scorer | M10 | `POST /score` |
| verdict | M11 | `POST /verdict`, `POST /whatif`, `GET /config` |
| critic | M12 | `POST /check`, `POST /rail`, `POST /challenge` |
| agentops | M13 | `POST /trace`, `GET /runs/{id}/trace`, `GET /runs/{id}/cost`, `GET /metrics`, `GET /dashboard`, `GET /registry`, `GET /drift`, `POST /drift/snapshot` |
| postgres, redis | M2 | pgvector/pgvector:pg16 image; redis:7 |

## Endpoint shapes (schemas in `idea_common.schemas`)
- **tools** `POST /fetch` `{source:"hn|github|reddit|yc|producthunt|web", query?:str, url?:str, limit?:int, params?:{}}` -> `{ok:bool, items:[{title,text,url,published_at,meta:{}}], cached:bool, blocked_reason:str|null, injections_stripped:int}`. `GET /stats` -> counters (fetches, cache_hits, blocked, injections_stripped, per-domain).
- **scouts** `POST /scout` -> `{source, fetched:int, cards:int, added:int}`; scouts turn items to `Card`s and `POST kb/ingest`.
- **kb** `POST /ingest {cards:[Card]}` -> `{added, dropped_dupes}` (dedupe by normalised url + content hash; idempotent). `POST /search SearchRequest` -> `SearchResponse` (hybrid BM25(tsvector)+vector(pgvector) + rerank; evidence_id `"<card_id>#c<n>"`). `GET /stats` -> `{cards, by_source:{}, freshness_days, coverage_by_niche:{}}`. `POST /niches/replace {niches:[{id,name,size,trend_slope,label,top_terms,monthly:[{month,launches,mentions}],gaps:[...]}]}`; `GET /niches` returns them. `GET /cards/export` pages `Card`s.
- **analyst** `POST /analyze` reads cards from kb export, clusters (hashing embeddings + simple k-means), names niches, monthly series from `published_at`, label `rising|flat|saturated`, gaps (complaint cards without matching product), writes via kb `/niches/replace`. `GET /gaps?niche=` -> `[{gap, niche, evidence_ids:[...]}]`.
- **ideation** `POST /ideas {run_id, profile, niche?, rounds?:<=3}` -> `{ideas:[{title,pitch,niche,gap,gap_evidence_ids:[...],dropped:false}], dropped:[{title,reason,objection_evidence_ids}], rounds_used}`. Ideator -> Gap Analyst -> Skeptic -> critic `/check`; idea dropped only if skeptic objection is evidence-backed. `POST /skeptic {run_id, idea, evidence:[Evidence]}` -> `{objections:[{dimension,claim,evidence_ids,strength}]}`.
- **validators** `POST /validate {run_id, idea, profile, evidence?:[Evidence]}` -> `{scores:[DimensionScore x6], gates:Gates, evidence:[Evidence], missing:[str], clarifying_questions:[str]}`. Four scorer agents in parallel via asyncio/threads: demand_pain, competition(+differentiation), feasibility(+learning), risk. Features computed in code (n_sources, n_platforms, complaint_count, trend_growth, competitor_count, effort_hours...). Score from scorer `POST /score`; no evidence ids -> `abstained=true, confidence=0`. Clarifying questions only if the answer would change a score/gate (e.g. missing hours/skills, ambiguous target user).
- **scorer** `POST /score ScoreRequest` -> `DimensionScore` (model `scorer-lora@vN`, else base, else fallback hosted; invalid JSON -> retry once -> hosted fallback logged). `GET /fallbacks` counter.
- **verdict** `POST /verdict VerdictRequest` -> `Verdict` (pure code; gates -> score -> confidence -> thresholds -> sensitivity -> what-if). `POST /whatif {request:VerdictRequest}` -> `{options:[{change,dimension,from,to,new_score,new_verdict,stable}]}`. Config from `VERDICT_CONFIG` file (default `config/verdict.yaml`, mounted from ConfigMap). Rubric registry version recorded in `Verdict.versions`.
- **critic** `POST /check {claims:[CheckClaim]}` -> `{results:[{claim,supported:bool,reason}]}` (evidence ids must exist in kb and quote must support claim). `POST /rail {text}` -> `{ok, reason}` input rail (injection + off-topic/abuse). `POST /challenge {run_id, claim, evidence_ids}` -> `{verdict:"defended|removed", reason, supported_ids}`.
- **agentops** `POST /trace TraceRecord` (append to `TRACE_DIR/<run_id>.jsonl` + index); `GET /runs/{id}/trace`; replay CLI `python -m src.replay <run_id>` using recorded tool outputs. Prometheus `/metrics`: cost per verdict, latency per agent, cache hit rate, fallbacks, approvals, blocked injections. `/dashboard` HTML reading same data. `/registry` lists prompts/ + rubrics/ versions (files in git). Drift: after ingestion compare freshness, niche coverage, verdict distribution; stored in `eval/results/drift_*.json`.
- **orchestrator** `POST /runs {type:"validate"|"discover", idea?, niche?, profile, idea_id?, user_id?, budget_usd?}` -> `{run_id}`. State machine (explicit states, testable, injectable clients): validate = intake(rail+clarify) -> evidence -> scorers -> verdict -> challenge -> stability -> card; discover = niches -> ideation loop -> validate survivors -> rank. Events (SSE): `{type:"agent|tool|llm|state|approval_required|question|result|error", agent, detail, spend_usd, ts}`. Budget caps (tokens/pages/steps/usd, `config/budgets.yaml`): when next step would exceed -> emit `approval_required {action,cost_usd}` and wait for `POST /runs/{id}/approve {decision}`; clarifying `question` waits for `POST /runs/{id}/answer {answer}`. Retries + per-call timeouts; re-run only changed parts (cache scores by (idea_hash, dimension, rubric_ver)). On finish POST `GATEWAY_URL/internal/results` `{run_id, idea_id, version, type, result}`. `POST /whatif {idea_id, version, run_id, change}` re-runs scorers+engine -> new version result. `POST /challenge {run_id, claim, evidence_ids, dimension}` -> critic; if removed: lower score 0.5 (max 1.0 total) & confidence 0.1 via verdict engine (`objections`), return new verdict.
- **gateway** public API exactly as guide s3 (`/auth/register|login`, `/profile`, `/discover`, `/validate`, `/runs/{id}`, `/runs/{id}/events`, `/runs/{id}/answer|approve`, `/ideas`, `/ideas/{id}/versions|challenge|whatif`, `/compare?a=&b=`, `/metrics`, `/health`, `/ready`) plus internal `POST /internal/results` (orchestrator -> persists verdict/dimension_scores/versions) . Layered: routes/services/repositories. Migrations: numbered `.sql` files + tiny runner. Cache key = hash(idea_text, profile fields, rubric_version, config_version); expose `X-Cache: HIT|MISS` + metric. Rate limit (per user/IP, Redis or memory). Auth: stdlib pbkdf2 + HMAC-signed token (no extra deps), `JWT_SECRET` env.

## Shared files
- `data/cards_snapshot.jsonl` — one `Card` per line (>=1500, >=3 sources). Owner: tools/scouts agent.
- `config/verdict.yaml` (weights per goal, T_go 70, T_no 50, floor 1.5, conf min 0.5, sensitivity 20%, versions). Owner: verdict agent.
- `config/budgets.yaml`, `config/sources.yaml` (allow-list, per-domain rate limits). Owners: orchestrator, tools.
- `rubrics/<dimension>.yaml` + `rubrics/registry.yaml` (`rubrics_version: r1`). Owner: verdict agent. `prompts/*.md` versioned (name `@vN` in file header); owners: whoever uses them.
- `eval/retrieval_queries.jsonl` (kb agent), `eval/labelled_ideas.jsonl` (agentops agent), `eval/results/`.
- Postgres: `DATABASE_URL`; Redis: `REDIS_URL`. kb/gateway create their own tables (prefix `kb_` for kb).

## Cluster
Namespace `idea-validator`, local cluster k3d (Calico/Cilium needed for NetworkPolicy; see platform agent). Only `tools` has internet egress. Image tags = git SHA. All config via env/ConfigMap.
