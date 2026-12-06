# Known limits

1. **Eval labels are drafts.** The 46 labelled ideas in `eval/labelled_ideas.jsonl` were not hand-verified by the team. Agreement 39.1% and false-GO 0 describe the engine against those drafts, not against ground truth. The regression gate (`eval/baseline.json`, min agreement 0.35) is set from this run and must be re-baselined after relabelling.
2. **Fine-tuning has not been run.** The 420-example dataset exists (heuristic labels), the 80-row human check (`jobs/finetune/data/to_check.csv`) is not done, no model is trained, and no comparison numbers exist. The scorer falls back to the hosted model.
3. **Stub backend for bulk eval.** The 46-idea eval used the deterministic stub, not a real model. Only sample runs (24/24 e2e locally) used a real model.
4. **Hashing embeddings.** 256-dim feature hashes are lexical. Vector-only recall@5 is 0.111; hybrid only ties keyword (0.756). A real sentence-embedding model is the next step.
5. **Learning and risk often abstain** because evidence for them is thin; they are excluded from the score (ADR 0006), so verdicts often rest on four to five dimensions.
6. **Groq free tier.** 8,000 tokens/min and 200,000 tokens/day per model; one Validate is about 20k tokens. Agents are spread over three models with 429 fail-over.
7. **Reddit and Product Hunt connectors** need credentials we did not use; the snapshot has 3 sources.
8. **GitHub-side evidence pending:** protected main, PR checks screenshots, merge-conflict PR, Actions green/red runs. The workflow file exists but has not been captured here.
9. **Jenkins:** build #5 is green with DEPLOY=false, so deploy/smoke/nightly stages were not run by Jenkins; #6 is the intentional FORCE_FAIL run; #1-4 failed during setup.
10. **Telemetry gaps and drift:** the AgentOps dashboard shows cache-hit rate 0% and approvals {} because those counters are not fed into it. Two drift snapshots exist with identical KB stats, so no drift has been observed. Real-Groq what-if takes ~5 min (gateway timeout 900 s); Discover/History screenshots used the stub scorer after the daily quota ran out.
11. **Single replica agentops and JSONL traces** (ADR 0004); no retention policy.
12. **Contribution table and AI log "What you changed" column** are for the team to fill.
