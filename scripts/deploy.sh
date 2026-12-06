#!/usr/bin/env bash
# usage: scripts/deploy.sh <tag>  [REGISTRY=k3d-registry:5000 override via env]
set -euo pipefail
. "$(dirname "$0")/lib.sh"; cd "$ROOT"
TAG="${1:?usage: $0 <tag>}"; REG="${REGISTRY:-$REG_CLUSTER}"
O=.deploy-overlay; mkdir -p $O
{
  echo "apiVersion: kustomize.config.k8s.io/v1beta1"; echo "kind: Kustomization"
  echo "resources: [../k8s]"; echo "images:"
  for s in $SERVICES; do echo "- {name: idea/$s, newName: $REG/idea/$s, newTag: \"$TAG\"}"; done
} > $O/kustomization.yaml
kubectl apply -f k8s/namespace.yaml
# secret from .env (never in repo)
if [ -f .env ]; then
  set -a; . ./.env; set +a
  kubectl -n $NS create secret generic app-secrets \
    --from-literal=JWT_SECRET="${JWT_SECRET:-dev-secret}" \
    --from-literal=POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-idea}" \
    --from-literal=DATABASE_URL="postgresql://idea:${POSTGRES_PASSWORD:-idea}@postgres:5432/idea" \
    --dry-run=client -o yaml | kubectl apply -f -
  # model + GitHub keys live in their own Secret, mounted ONLY by the tools pod (the single egress point; ADR 0005)
  kubectl -n $NS create secret generic llm-secrets \
    --from-literal=ANTHROPIC_API_KEY="${ANTHROPIC_API_KEY:-}" \
    --from-literal=GROQ_API_KEY="${GROQ_API_KEY:-}" \
    --from-literal=GITHUB_TOKEN="${GITHUB_TOKEN:-}" \
    --dry-run=client -o yaml | kubectl apply -f -
else
  kubectl -n $NS get secret app-secrets >/dev/null || { echo "no .env and no app-secrets: cp .env.example .env"; exit 1; }
fi
kubectl kustomize --load-restrictor=LoadRestrictionsNone $O | kubectl apply -f -
for d in $SERVICES; do kubectl -n $NS rollout status deploy/$d --timeout=180s; done
kubectl -n $NS rollout status statefulset/postgres --timeout=180s
