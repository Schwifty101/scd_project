# 0005: Hosted-model calls go through the tool layer (M5)

Status: Accepted

Context: The NetworkPolicy gives only the tool layer internet egress. Our first cluster deploy ran every agent against
Groq directly; scorer, validators, ideation and critic could not reach `api.groq.com`, so verdicts degraded to
INSUFFICIENT_EVIDENCE and Discover returned nothing, while the same code passed locally (no policy there).

Options: (1) open egress to the model API for the agent pods, (2) a second egress exception per agent, (3) route all
model calls through the tool layer with a `POST /llm` endpoint.

Decision: (3). `LLM_BACKEND=proxy` in the cluster; `idea_common.llm.complete()` posts to `tools:/llm`. The tool layer holds
the key (own `llm-secrets` Secret, mounted only there) and makes the upstream call. With no key it answers
`{"backend":"stub"}` and the caller uses its own deterministic stub.

Why: keeps the spec's invariant that M5 is the single controlled exit, and the key exists in one pod instead of 13.
The NetworkPolicy stays simple and the egress test (non-M5 pod fails, M5 pod works) stays meaningful.

Cost: one extra hop per model call (a few ms) and the tool layer becomes a bottleneck/single point of failure for
model calls; rate limiting is enforced there (Groq free tier: 8k tokens/min per model, so calls are spread over two
models with 429 fail-over).

AI use: problem found by running the e2e in the cluster; fix drafted by AI, trade-offs reviewed by us.

## Addendum: Groq free-tier limits shaped the model routing
Measured from the API headers and 429 bodies: each model has its own 8,000 tokens/minute and 200,000 tokens/day budget.
One Validate run costs roughly 20k tokens (about 10 calls), so a full day of development exhausted a single model.
Agents are therefore spread over three models (`openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-120b`) with a
stable agent-to-model mapping (consistent scoring) and fail-over to the next model on 429. Bulk evaluation runs use the
deterministic stub backend; only samples run on the real model.
