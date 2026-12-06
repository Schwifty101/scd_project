# sourced by other scripts
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NS=idea-validator
REG_HOST=localhost:5001      # push from host
REG_CLUSTER=k3d-registry:5000 # pull from inside cluster
SERVICES="gateway ui orchestrator scouts tools kb analyst ideation validators scorer verdict critic agentops"
IMAGES="$SERVICES evaluation"   # evaluation = jobs/evaluation/Dockerfile (agentops agent)
dockerfile() { if [ "$1" = evaluation ]; then echo jobs/evaluation/Dockerfile; else echo "services/$1/Dockerfile"; fi; }
