# AI usage log

Rule: every AI-assisted change gets a row. Rows below describe what the AI did. The column "What you changed" is for the
team: it is deliberately not filled by the AI because only the students know what they edited or rejected.

| Date | Tool | What was asked | What the AI produced | What you changed | Why / risk |
|---|---|---|---|---|---|
| 2026-12-06 | Claude Code (lead session) | Scaffold repo, shared `common` package, build contracts (`docs/CONTRACTS.md`) | Repo layout, shared schemas/llm/trace/svc/embed code, contracts | TO FILL BY TEAM | Speeds boilerplate; contracts keep 13 modules consistent. Review: schema fields, defaults |
| 2026-12-06 | Claude Code, parallel sub-agents (one per module) | Implement services M1-M13 against the contracts, each in its own directory | Service code, unit tests, configs | TO FILL BY TEAM | Parallelism; risk of inconsistent style and untested seams. Review each module you present |
| 2026-12-06 | Claude Code (platform sub-agent) | Dockerfiles, compose, k8s manifests, scripts, GitHub Actions, Jenkinsfile | Infra files | TO FILL BY TEAM | Infra boilerplate; verify against the live cluster yourself |
| 2026-12-06 | Claude Code | KB hybrid search, rerank, retrieval queries and harness (ADR 0001) | Code, 30 paraphrased queries, labels | TO FILL BY TEAM | Queries and labels were AI-assisted; re-check labels by hand. Numbers come from running the harness |
| 2026-12-06 | Claude Code | Verdict engine, config, rubrics, unit tests incl. worked example | Engine, tests | TO FILL BY TEAM | Verify the worked-example arithmetic yourself (70.5 / 69.87 / 73.5) |
| 2026-12-06 | Claude Code | Eval harness, 46 draft labelled ideas, tuning | Labels (DRAFT), harness, tuning report | TO FILL BY TEAM | Labels are drafts, not ground truth; relabel by hand before trusting agreement numbers |
| 2026-12-06 | Claude Code | Fine-tuning pipeline (dataset builder, train/eval scripts, Colab notebook) | Scripts, 420 heuristic-labelled examples | TO FILL BY TEAM | Nothing trained; labels are heuristic; human check of 80 rows still required |
| 2026-12-06 | Groq (hosted open models, via tool layer) | Run as the hosted scorer/agent LLM in real-model runs | Dimension scores, ideas, objections at runtime | TO FILL BY TEAM | Free-tier limits; outputs are validated, and the verdict is computed by code, not by the model |
| 2026-12-06 | Claude Code | Debug cluster e2e (egress via tool layer ADR 0005; abstain rule ADR 0006; cache key ADR 0007) | Diagnoses and fixes | TO FILL BY TEAM | Trade-offs reviewed by the team: confirm you can explain each |
| 2026-12-06 | Claude Code | Write this report, KNOWN_LIMITS, ADRs 0006/0007 from real run output | Text, SVG diagram | TO FILL BY TEAM | Check every number against `eval/`, `docs/resources.md`; fill names in the contribution table |

## What the team still must review
- Hand-check the fine-tuning test rows (`jobs/finetune/data/to_check.csv`) and the 46 eval labels.
- Run the Colab training and fill the comparison table and the "did not help" case.
- Capture the pending screenshots (GitHub, Jenkins green, rollback, drift) and re-run Jenkins with Docker available.
- Read each module you will be asked about in the viva; be able to explain it without the AI.
