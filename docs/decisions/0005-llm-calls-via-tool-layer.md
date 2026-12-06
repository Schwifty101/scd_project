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
