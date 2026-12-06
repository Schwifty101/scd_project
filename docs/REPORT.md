# CS4032 Idea Generator and Go/No-Go Validator: Submission Report

Team: two students (names in CONTRIBUTION_TABLE.md). Repo layout, start commands and contracts: `README.md`, `docs/CONTRACTS.md`. All numbers below come from files in the repo (`eval/`, `docs/resources.md`, `jobs/finetune/data/stats.json`); where something was not run, it says so.

## 1. Summary and changes from the architecture

The system finds product niches from public data (Discover) and judges a user's idea (Validate) with a Go / Pivot / No-Go verdict backed by evidence links. It is 13 FastAPI containers plus Postgres (pgvector) and Redis on a local k3d cluster. LLM agents gather evidence and score six dimensions against rubrics; **the verdict itself is code** ([ADR 0003](decisions/0003-verdict-engine-is-code.md)), so the same scores always give the same verdict.

Changes from the original architecture, all driven by something we measured or broke:

| Change | Reason |
|---|---|
| LLM calls go through the tool layer (`POST tools:/llm`, `LLM_BACKEND=proxy`) | NetworkPolicy gives only `tools` internet egress; direct Groq calls from agents failed in the cluster (ADR 0005) |
| Abstained dimensions are excluded from the score, engine `m11@v2` | They were scored 0 and subtracted up to 30 points (ADR 0006) |
| Cache key hashes the whole verdict config | Stale verdicts survived a rule change under an unchanged version label (ADR 0007) |
| Keyword leg of search re-ranked by IDF coverage; vector weight 0.1 | `ts_rank_cd` let generic words drown distinctive ones (ADR 0001) |
| Agents spread over three Groq models with 429 fail-over; bulk eval on the stub | Free-tier token limits (section 6) |
| Traces as JSONL files, not a DB | Simplest thing that supports replay (ADR 0004) |
| NetworkPolicy enforced by k3s' built-in controller | No Calico/Cilium needed (ADR 0002) |

Not finished: fine-tuning is prepared but **not run**; eval labels are **drafts**; GitHub-side evidence (protected main, PRs, Actions) is pending; Jenkins deploy stages were not run (section 8).

## 2. Modules and architecture figure

<svg viewBox="0 0 900 470" width="100%" xmlns="http://www.w3.org/2000/svg" font-family="Helvetica, Arial, sans-serif" font-size="12">
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#444"/></marker></defs>
<rect x="5" y="5" width="890" height="460" fill="#fafafa" stroke="#bbb" rx="8"/>
<text x="15" y="24" font-weight="bold">Namespace idea-validator (default-deny NetworkPolicy; only app=tools reaches the internet)</text>
<rect x="20" y="40" width="110" height="40" fill="#dbeafe" stroke="#2563eb" rx="5"/><text x="75" y="64" text-anchor="middle">User / browser</text>
<rect x="170" y="40" width="110" height="40" fill="#dbeafe" stroke="#2563eb" rx="5"/><text x="225" y="57" text-anchor="middle">ui (nginx)</text><text x="225" y="72" text-anchor="middle" font-size="10">M1</text>
<rect x="330" y="40" width="130" height="40" fill="#dbeafe" stroke="#2563eb" rx="5"/><text x="395" y="57" text-anchor="middle">gateway</text><text x="395" y="72" text-anchor="middle" font-size="10">M1+M2 auth, API, cache</text>
<rect x="520" y="40" width="130" height="40" fill="#fde68a" stroke="#d97706" rx="5"/><text x="585" y="57" text-anchor="middle">orchestrator</text><text x="585" y="72" text-anchor="middle" font-size="10">M3 state machine</text>
<line x1="130" y1="60" x2="170" y2="60" stroke="#444" marker-end="url(#a)"/><line x1="280" y1="60" x2="330" y2="60" stroke="#444" marker-end="url(#a)"/><line x1="460" y1="60" x2="520" y2="60" stroke="#444" marker-end="url(#a)"/>
<rect x="20" y="130" width="110" height="40" fill="#dcfce7" stroke="#16a34a" rx="5"/><text x="75" y="147" text-anchor="middle">scouts</text><text x="75" y="162" text-anchor="middle" font-size="10">M4 (CronJob)</text>
<rect x="160" y="130" width="110" height="40" fill="#dcfce7" stroke="#16a34a" rx="5"/><text x="215" y="147" text-anchor="middle">analyst</text><text x="215" y="162" text-anchor="middle" font-size="10">M7 niches, gaps</text>
<rect x="300" y="130" width="110" height="40" fill="#dcfce7" stroke="#16a34a" rx="5"/><text x="355" y="147" text-anchor="middle">kb</text><text x="355" y="162" text-anchor="middle" font-size="10">M6 hybrid search</text>
<rect x="450" y="130" width="110" height="40" fill="#fde68a" stroke="#d97706" rx="5"/><text x="505" y="147" text-anchor="middle">ideation</text><text x="505" y="162" text-anchor="middle" font-size="10">M8 +skeptic</text>
<rect x="590" y="130" width="120" height="40" fill="#fde68a" stroke="#d97706" rx="5"/><text x="650" y="147" text-anchor="middle">validators</text><text x="650" y="162" text-anchor="middle" font-size="10">M9 four scorer agents</text>
<rect x="740" y="130" width="130" height="40" fill="#fde68a" stroke="#d97706" rx="5"/><text x="805" y="147" text-anchor="middle">scorer</text><text x="805" y="162" text-anchor="middle" font-size="10">M10 LoRA / base / hosted</text>
<line x1="585" y1="80" x2="505" y2="130" stroke="#444" marker-end="url(#a)"/><line x1="585" y1="80" x2="650" y2="130" stroke="#444" marker-end="url(#a)"/>
<line x1="710" y1="150" x2="740" y2="150" stroke="#444" marker-end="url(#a)"/><line x1="450" y1="150" x2="410" y2="150" stroke="#444" marker-end="url(#a)"/>
<line x1="160" y1="150" x2="130" y2="150" stroke="#444" marker-end="url(#a)" transform="rotate(180 145 150)"/><line x1="270" y1="150" x2="300" y2="150" stroke="#444" marker-end="url(#a)"/>
<rect x="590" y="210" width="120" height="40" fill="#fecaca" stroke="#dc2626" rx="5"/><text x="650" y="227" text-anchor="middle">verdict</text><text x="650" y="242" text-anchor="middle" font-size="10">M11 pure code</text>
<rect x="450" y="210" width="110" height="40" fill="#fecaca" stroke="#dc2626" rx="5"/><text x="505" y="227" text-anchor="middle">critic</text><text x="505" y="242" text-anchor="middle" font-size="10">M12 check, rail</text>
<line x1="650" y1="170" x2="650" y2="210" stroke="#444" marker-end="url(#a)"/><line x1="585" y1="80" x2="590" y2="225" stroke="#444" stroke-dasharray="3" marker-end="url(#a)"/><line x1="505" y1="170" x2="505" y2="210" stroke="#444" marker-end="url(#a)"/>
<rect x="150" y="300" width="130" height="44" fill="#e5e7eb" stroke="#555" rx="5"/><text x="215" y="319" text-anchor="middle">postgres (pgvector)</text><text x="215" y="334" text-anchor="middle" font-size="10">cards, verdicts, users</text>
<rect x="300" y="300" width="100" height="44" fill="#e5e7eb" stroke="#555" rx="5"/><text x="350" y="319" text-anchor="middle">redis</text><text x="350" y="334" text-anchor="middle" font-size="10">cache, rate limit</text>
<line x1="355" y1="170" x2="230" y2="300" stroke="#444" marker-end="url(#a)"/><line x1="395" y1="80" x2="350" y2="300" stroke="#444" stroke-dasharray="3" marker-end="url(#a)"/>
<rect x="470" y="300" width="140" height="44" fill="#ede9fe" stroke="#7c3aed" rx="5"/><text x="540" y="319" text-anchor="middle">agentops (M13)</text><text x="540" y="334" text-anchor="middle" font-size="10">traces, cost, dashboard, drift</text>
<text x="640" y="316" font-size="10" fill="#7c3aed">every service POSTs /trace (violet dotted, not all drawn)</text>
<line x1="505" y1="250" x2="530" y2="300" stroke="#7c3aed" stroke-dasharray="4" marker-end="url(#a)"/><line x1="650" y1="250" x2="580" y2="300" stroke="#7c3aed" stroke-dasharray="4" marker-end="url(#a)"/><line x1="805" y1="170" x2="600" y2="300" stroke="#7c3aed" stroke-dasharray="4" marker-end="url(#a)"/>
<rect x="300" y="390" width="150" height="48" fill="#fed7aa" stroke="#ea580c" stroke-width="2" rx="5"/><text x="375" y="410" text-anchor="middle" font-weight="bold">tools (M5)</text><text x="375" y="426" text-anchor="middle" font-size="10">fetch, /llm proxy, injection strip</text>
<rect x="560" y="390" width="140" height="48" fill="#f3f4f6" stroke="#555" stroke-dasharray="5" rx="24"/><text x="630" y="410" text-anchor="middle">Internet</text><text x="630" y="426" text-anchor="middle" font-size="10">HN, GitHub, YC, Groq</text>
<line x1="450" y1="414" x2="560" y2="414" stroke="#ea580c" stroke-width="3" marker-end="url(#a)"/><text x="455" y="406" font-size="10" fill="#ea580c">only egress</text>
<line x1="75" y1="170" x2="310" y2="395" stroke="#444" marker-end="url(#a)"/><line x1="805" y1="170" x2="450" y2="400" stroke="#444" stroke-dasharray="3" marker-end="url(#a)"/><line x1="650" y1="130" x2="440" y2="392" stroke="#444" stroke-dasharray="3"/>
<text x="20" y="440" font-size="10">solid = request path; dotted = secondary (LLM calls to /llm, gateway DB/cache). scouts and the model-calling agents reach the outside only via tools.</text>
</svg>

Modules (all on port 8000, one container each; see `docs/CONTRACTS.md` for endpoints):

| # | Service | Role |
|---|---|---|
| M1 | ui, gateway | Static UI; public API, auth (pbkdf2 + HMAC token), rate limit, SSE proxy |
| M2 | postgres, redis, gateway repos | Storage, cache (`X-Cache: HIT/MISS`), migrations |
| M3 | orchestrator | State machine for validate and discover, budgets, approval and question pauses |
| M4 | scouts | Turn HN / GitHub / YC items into cards, ingest into the KB (CronJob) |
| M5 | tools | The only egress: fetch with allow-list, rate limits, prompt-injection stripping; `/llm` proxy |
| M6 | kb | Card store, hybrid search (ADR 0001) |
| M7 | analyst | Clustering into niches, trend label, gaps |
| M8 | ideation | Ideator, gap analyst, skeptic loop (at most 3 rounds) |
| M9 | validators | Four scorer agents in parallel; features computed in code |
| M10 | scorer | `/score` with LoRA model, base, or hosted fallback (logged) |
| M11 | verdict | Pure-code engine, what-if |
| M12 | critic | Evidence-supports-claim check, input rail, challenge |
| M13 | agentops | Traces, cost, Prometheus metrics, dashboard, registry, drift |

## 3. Verdict design

**Pipeline** (`services/verdict/src/engine.py`): gates, then weighted score, then confidence, then thresholds, then sensitivity, then what-if. Config: `config/verdict.yaml` (ConfigMap in k8s), engine `m11@v2`, rubrics `r1`.

**Gates** (any failure overrides the score):

| Gate | Passes when | On failure |
|---|---|---|
| evidence | at least 3 sources and 2 platforms | INSUFFICIENT_EVIDENCE |
| feasibility | estimated effort hours <= user's available hours | NO-GO with "reduce scope by N hours" |
| risk | no risk blocker found | NO-GO |
| duplicate | no existing product duplicate, or differentiation >= 3 | NO-GO |

**Score and weights.** Six dimensions scored 0 to 5 (demand_pain, competition, differentiation, feasibility, risk, learning). Weights depend on the user's goal and sum to 100; score = sum(weight x score) / 5, range 0 to 100.

| Goal | demand | competition | differentiation | feasibility | risk | learning |
|---|---|---|---|---|---|---|
| startup | 25 | 20 | 20 | 15 | 15 | 5 |
| portfolio | 15 | 15 | 15 | 25 | 10 | 20 |
| course_project | 10 | 10 | 15 | 35 | 10 | 20 |

**Thresholds.** GO if score >= 70 (T_go) and no core dimension below the floor 1.5; PIVOT if >= 50 (T_no) or the floor is breached; else NO-GO. Overall confidence = 0.7 x mean dimension confidence + 0.3 x min(1, sources/5); below 0.5 the verdict is INSUFFICIENT_EVIDENCE. A challenged claim that the critic removes lowers a score by 0.5 per objection (cap 1.0) and confidence by 0.1.

**Rubrics.** `rubrics/<dimension>.yaml`, registry `r1`. Each has anchors 0 to 5 tied to features computed in code (for demand_pain: complaint_count, n_platforms, n_sources, trend_growth; score 4 means 11 to 20 complaints on at least 3 platforms with growth 0.2 to 0.5), six worked examples, and the rule "no evidence ids means abstain with confidence 0". Rubric and engine versions are stored in every verdict.

**Worked example (verified by unit tests, `services/verdict/tests/test_engine.py::test_worked_example`).** Portfolio goal, scores (demand 3.5, competition 2.0, differentiation 3.0, feasibility 4.0, risk 3.5, learning 4.5), all confidence 0.9:

- Score = (15x3.5 + 15x2.0 + 15x3.0 + 25x4.0 + 10x3.5 + 20x4.5) / 5 = 352.5 / 5 = **70.5**, GO, weakest dimension competition.
- Sensitivity: 14 re-runs move each weight by +/-20% (spreading the change over the others) and the least-confident score by +/-1. Lowering the feasibility weight by 20% gives **69.87 (PIVOT)**, so the verdict is marked BORDERLINE, not STABLE.
- What-if: with competition at 1.5 the score is 69.0 (PIVOT); raising competition from 1.5 to 3.0 gives **73.5**, GO, and that GO survives all 14 re-runs (stable), so it is offered as the smallest stable change.

**Tuning (`eval/results/tuning.md`).** Threshold search ran on 30 train ideas (agreement minus 3x false-GO) and was checked on 16 held-out. Proposed values equal the current ones (T_go 70, T_no 50, floor 1.5), so the diff is empty and nothing was changed. Before and after confusion matrices are identical (rows = human draft label, columns = predicted):

| Train (30) before = after | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 1 | 3 | 0 | 5 |
| PIVOT | 1 | 5 | 1 | 1 |
| NO-GO | 0 | 1 | 4 | 3 |
| INSUFFICIENT | 0 | 2 | 0 | 3 |

Train agreement 43.3%, false-GO 0.

| Holdout (16) before = after | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 0 | 1 | 1 | 3 |
| PIVOT | 1 | 1 | 0 | 1 |
| NO-GO | 0 | 3 | 2 | 1 |
| INSUFFICIENT | 0 | 0 | 0 | 2 |

Holdout agreement 31.2%, false-GO 0. Honest reading: tuning thresholds does not help; the disagreements are mostly INSUFFICIENT_EVIDENCE predicted where the draft says GO, which is a data and label issue, not a threshold issue. The practical safety property is the one we care about: no draft NO-GO was predicted GO.

**Abstained-dimension rule and why (ADR 0006).** A dimension with no evidence ids abstains. Originally it counted as 0, so an idea lost up to 30 points of its score just for missing data, and the floor rule could force PIVOT on a dimension nobody measured. Now abstained dimensions get weight 0, the other weights are renormalised to 100, and they are skipped by the floor and the weakest-dimension pick. Guards: fewer than 4 scored dimensions gives INSUFFICIENT_EVIDENCE; their confidence of 0 still drags overall confidence down; the verdict names what was excluded. "Unknown" is not "bad", but it must stay visible.

## 4. Knowledge base

**Sources (3), 3,298 cards** (`data/README.md`, fetched 2026-12-06, public text and URL only, text truncated to 600 chars):

| Source | Cards | Notes |
|---|---|---|
| Hacker News (Algolia API) | 1,320 | 519 complaint, 696 product, 105 discussion; 24 monthly windows |
| YC directory (yc-oss mirror) | 898 | most recently launched first |
| GitHub (REST search) | 1,080 | repos created in the last 24 months |

Reddit and Product Hunt connectors exist but need credentials and were not used. Cards are deduplicated by normalised URL and content hash.

**Retrieval** (30 hand-written paraphrased queries over the snapshot, 21 train and 9 held-out; ADR 0001):

| Mode | recall@5 | MRR |
|---|---|---|
| vector only | 0.111 | 0.106 |
| keyword (IDF-weighted) | 0.756 | 0.739 |
| hybrid + rerank | 0.756 | 0.723 |

Honest reading: **hybrid only ties keyword** on recall (MRR is slightly lower). The reason is that our embeddings are a 256-dim feature hash (lexical, no semantics), so the vector leg is near noise (0.111) and cannot recover synonym misses such as "phone" vs "voice agent" or "k8s" vs "kubernetes". We kept the vector leg at weight 0.1 only as an upgrade path. The held-out set (9 queries, recall 1.0) is small and easy, so treat about 0.75 as the real figure. The next step is a real sentence-embedding model, not more weight tuning.

## 5. Fine-tuning

Goal: a small model (Qwen2.5-1.5B-Instruct, 4-bit QLoRA, r=16) that outputs the scorer JSON, served as a GGUF on CPU. **Status: dataset built; human check not done; training not run.** All of `jobs/finetune/` is scripts and tests.

| Item | Value (`jobs/finetune/data/stats.json`) |
|---|---|
| Examples | 420 (all six dimensions, score levels 0 to 5 where reachable) |
| Ideas | 140; split **by idea** (no idea in two splits) |
| Train / val / test | 297 / 39 / 84 |
| Excluded | 46 ids from the eval set |
| Labels | **heuristic** (rubric function, `label_source: heuristic`), not ground truth |
| Rows to hand check | 80 test rows in `data/to_check.csv`: **NOT yet done**; no human labels exist |

The README asks for at least 60 hand-checked rows; the pipeline refuses to report metrics on unchecked rows unless `--allow-unchecked`, and then stamps an UNCHECKED banner.

Comparison table (metrics defined in `jobs/finetune/evaluate.py`):

| Metric | Base model | Fine-tuned | Hosted (Groq) |
|---|---|---|---|
| MAE vs human score | not run | not run | not run |
| Share within 1 point | not run | not run | not run |
| Valid-JSON rate | not run | not run | not run |
| Share of real evidence ids | not run | not run | not run |
| Latency, cost per score | not run | not run | not run |

**One case where fine-tuning did not help.** Pending the Colab run. We will pick a test row where the fine-tuned score is further from the human score than the base or hosted one, and explain why. Nothing is claimed here until that run exists.

## 6. AgenticOps

- **Tracing.** Every agent step (tool, LLM, decision) is a record posted to agentops and appended to `TRACE_DIR/<run_id>.jsonl` (ADR 0004); `GET /runs/{id}/trace`, `/cost`, and a replay CLI that reuses recorded tool outputs. Single replica, no retention policy.
- **Budgets** (`config/budgets.yaml`): default 0.5 USD per run, hard cap 2.0 USD, 400k tokens, 60 steps, 100 pages. When the next step would exceed a cap the orchestrator emits `approval_required` and waits for `/approve`; 120 s without an answer counts as a decline. Calls have timeouts and 2 retries with backoff.
- **Registry.** `/registry` lists versions of prompts (`@vN` headers) and rubrics (`r1`) from files in git; each verdict records engine, rubric and profile-weight versions.
- **Eval harness.** `eval/` runs the 46 labelled ideas through the engine and reports agreement, false-GO and cost. Latest offline run (`eval_20261206T155623Z`): **46 ideas, agreement 39.1%, false-GO 0, cost 0.00 USD (stub), 0 behaviour failures.** The labels are **DRAFTS**, not verified. The regression gate in `eval/baseline.json` (min agreement 0.35, max false-GO 1) is set from this run and the harness's own gate against 0.5 fails, which we report rather than hide.

| human \ predicted | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 1 | 4 | 1 | 8 |
| PIVOT | 2 | 6 | 1 | 2 |
| NO-GO | 0 | 4 | 6 | 4 |
| INSUFFICIENT | 0 | 2 | 0 | 5 |

- **Drift.** `/drift/snapshot` and `/drift` compare freshness, niche coverage and verdict distribution between snapshots. Two snapshots were taken; the KB stats were identical, so the report shows no change. That demonstrates the mechanism, not a detected drift.
- **Dashboard.** `/dashboard` (agentops) and Prometheus `/metrics`. It shows 35 runs and 30 verdicts at about 0.0004 USD per verdict. Known limit: **cache-hit rate reads 0% and approvals read {}** because those counters are not fed into AgentOps (the gateway cache and approvals do work; only the telemetry is missing).
- **Groq free tier.** Each model allows 8,000 tokens per minute and 200,000 tokens per day; one Validate run costs about 20k tokens (about 10 calls), so one development day exhausted a model. Routing: `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-120b` with a stable agent-to-model mapping and fail-over on 429 (ADR 0005). Bulk evaluation uses the stub backend; the real model ran the end-to-end flow **24 of 24 times locally**. In the final real-Groq runs a what-if takes about 5 minutes on the rate-limited free tier, so the gateway what-if timeout is 900 s. The Discover and History/compare screenshots were captured on the deterministic stub scorer because the daily Groq quota was exhausted.

## 7. Platform

**Pipeline.** GitHub Actions `pr-checks` on every PR: ruff, mypy per service, pytest per service (one session each), retrieval quality gate, UI tests; Docker build for all 13 images with Trivy (fail on CRITICAL); `kubectl kustomize | kubeconform`. Jenkins (`Jenkinsfile`): Checkout, Test (lint + verdict + common tests), Build and push (tag = short git SHA to the local registry), Deploy, Smoke test, Nightly evaluation; `FORCE_FAIL` demonstrates a red run. Status (console logs in `docs/jenkins/`): builds #1 to #4 failed while the pipeline was being set up; **#5 is green with DEPLOY=false** (tests and image build/push pass, deploy, smoke and nightly stages skipped by their `when` conditions, so deploy is not exercised by Jenkins); **#6 is red on purpose with FORCE_FAIL=true** (test stage fails, nothing after it runs).

**Kubernetes design** (`k8s/`, Kustomize, namespace `idea-validator`, local k3d): one Deployment and Service per module, Postgres StatefulSet with PVC, Redis, ConfigMaps for verdict, budgets and sources, Secrets for keys (example file only in git), Ingress to the UI, CronJobs for scouts, an evaluation Job, HPA on the gateway, liveness and readiness probes. `maxUnavailable=0` so old pods keep serving during a rollout.

**NetworkPolicy result.** Default deny for ingress and egress, then allow DNS, same-namespace traffic, Traefik to the UI, and internet egress only for `app=tools`. `scripts/test_networkpolicy.sh` result: **7 pods blocked from the internet (gateway, orchestrator, kb, scorer, validators, ideation, critic) and the tools pod reaches it, exit 0** (screenshot in the appendix). The cluster enforces egress because k3s ships the kube-router policy controller (ADR 0002).

**LLM via the tool layer (ADR 0005).** Agents call `tools:/llm`; the Groq key exists only in the tools pod's Secret. This kept the single-egress rule while fixing agents that could not reach the model.

**Requests and limits** (`docs/resources.md`): `kubectl top pods` sampled every 8 s for 60 s, idle then under synthetic LLM-free load (kb search, verdict, gateway health, UI). Rule: CPU request = max(2 x idle, 0.25 x peak); memory request = 1.25 x peak; limits = 2 x peak (CPU min 100m, memory min 128Mi). Examples: kb idle 10m, peak 948m, so request 240m, limit 1900m; verdict peak 482m, request 120m, limit 1000m; most LLM-bound services idle around 5 to 9m so request 10 to 20m and limit 100m. One manual override: the gateway CPU request was raised from the rule's 30m to 100m because the HPA scales at 70% of the request (21m) and held 5 replicas on near-idle traffic.

**Rollout and rollback.** `scripts/rollback_demo.sh` sets a non-existent image, expects the rollout to fail while old pods serve, runs `rollout undo`, and prints history. Verified: the bad image stalled with ImagePullBackOff while both old gateway pods kept serving, then `rollout undo` restored the last good revision (screenshots `rollout.png`, `rollback.png`).

## 8. Known limits and next steps

Full list in `docs/KNOWN_LIMITS.md`. The honest summary:

1. **Labels are drafts.** The 39.1% agreement and false-GO 0 are against 46 unverified labels. Next: the team relabels by hand, then re-baseline.
2. **Fine-tuning is pending.** Human check of 80 rows, Colab training, and the evaluation table in section 5 are still to do.
3. **The stub was used for bulk evaluation**; only sample and end-to-end runs used the real model.
4. **Hashing embeddings** make vector search near-useless (0.111 recall@5). Next: a real embedding model.
5. **Learning and risk often abstain**, so many verdicts rest on four or five dimensions (ADR 0006).
6. **Groq quota** (8k tokens per minute, 200k per day per model) limits real-model runs.
7. **GitHub steps pending:** protected main, PR and Actions screenshots, merge-conflict PR. Jenkins deploy stages were not run (green build is DEPLOY=false).
8. **Telemetry gaps:** dashboard cache-hit rate and approvals are not fed into AgentOps; drift snapshots so far show no change.
9. Contribution table and AI-usage "what you changed" column are for the team to complete.

## Appendix: Screenshots

