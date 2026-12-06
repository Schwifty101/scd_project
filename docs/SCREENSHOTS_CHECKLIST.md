# Screenshots checklist

| # | Screenshot | How |
|---|---|---|
| 1 | Protected main + PR checks | GitHub Settings > Branches; open PR page with checks |
| 2 | Merge-conflict PR | docs/GIT_WORKFLOW.md |
| 3 | Actions green + failing | Actions tab, `pr-checks` runs |
| 4 | Jenkins green + failing | Jenkins job page / stage view |
| 5 | All pods running | `kubectl -n idea-validator get pods -o wide` |
| 6 | Rollout + rollback | `scripts/rollback_demo.sh` |
| 7 | NetworkPolicy test | `scripts/test_networkpolicy.sh` (PASS lines) |
| 8 | UI screens | http://localhost:8080 (login, validate, live events, verdict card, compare) |
| 9 | Trace | `curl localhost:8010/runs/<id>/trace` or UI trace view |
| 10 | Dashboard | http://localhost:8010/dashboard (compose) / `kubectl -n idea-validator port-forward svc/agentops 8010:8000` |
| 11 | Drift report | `curl -X POST .../drift/snapshot; curl .../drift` |
| 12 | Retrieval result | `pytest eval/retrieval -q` |
| 13 | Fine-tuning comparison | evaluation job output / `scripts/check_eval.sh` (base vs LoRA) |
| 14 | Resources | `scripts/measure_resources.sh` -> docs/resources.md |
