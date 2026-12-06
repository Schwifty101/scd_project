# Idea Generator + Go/No-Go Validator (CS4032)

13 containers (gateway, ui, orchestrator, scouts, tools, kb, analyst, ideation, validators, scorer, verdict, critic, agentops) + Postgres(pgvector) + Redis.
The verdict is computed by code, never by an LLM ([ADR 0003](docs/decisions/0003-verdict-engine-is-code.md)).

## Start (docker compose, dev)
```bash
cp .env.example .env            # fill JWT_SECRET etc; LLM_BACKEND=stub works offline
docker compose up --build       # UI http://localhost:8080  API http://localhost:8000  agentops http://localhost:8010/dashboard
```

## Start (k3d / Kubernetes)
```bash
cp .env.example .env
scripts/cluster-up.sh                         # k3d + registry localhost:5001, UI at http://localhost:8080
TAG=$(git rev-parse --short=7 HEAD)
scripts/build_push_images.sh $TAG
scripts/deploy.sh $TAG
scripts/smoke_test.sh
scripts/test_networkpolicy.sh
```
Other: `scripts/rollback_demo.sh`, `scripts/check_eval.sh`, `scripts/validate_manifests.sh`, `scripts/measure_resources.sh`.

## Env vars (names in `.env.example`)
`ANTHROPIC_API_KEY`, `LLM_BACKEND` (stub|anthropic), `LLM_MODEL`, `JWT_SECRET`, `POSTGRES_PASSWORD`, `GITHUB_TOKEN`.
Wired automatically: `DATABASE_URL`, `REDIS_URL`, `<SVC>_URL`, `VERDICT_CONFIG`, `TRACE_DIR`.

## Ports
All services listen on 8000 (Service name = dir name). ui 8080. Compose publishes gateway 8000, ui 8080, agentops 8010, postgres 5432, redis 6379.

## Tests
```bash
pip install -r requirements-dev.txt ./common
for s in services/*/; do [ -d $s/tests ] && (cd $s && PYTHONPATH=. python -m pytest -q); done   # one session per service!
pytest eval/retrieval -q
node --test services/ui/tests/
ruff check .
```

## Layout
`common/` shared pkg | `services/<svc>/{src,tests,Dockerfile}` | `config/`, `rubrics/`, `prompts/` versioned config | `data/` card snapshot | `eval/`, `jobs/` evaluation |
`k8s/` Kustomize | `scripts/` | `.github/workflows/`, `Jenkinsfile`, `jenkins/` | `docs/`

## Docs
[Contracts](docs/CONTRACTS.md) | [Git workflow](docs/GIT_WORKFLOW.md) | [Screenshots checklist](docs/SCREENSHOTS_CHECKLIST.md) | [AI usage log](docs/AI_USAGE_LOG.md) | [Contribution table](docs/CONTRIBUTION_TABLE.md) | [Resources](docs/resources.md) | [Jenkins](jenkins/README.md) | [ADR 0002 NetworkPolicy](docs/decisions/0002-cluster-networkpolicy.md) | [ADR 0003 verdict is code](docs/decisions/0003-verdict-engine-is-code.md)
