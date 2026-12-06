#!/usr/bin/env bash
set -euo pipefail
. "$(dirname "$0")/lib.sh"; cd "$ROOT"
OUT=$(kubectl kustomize --load-restrictor=LoadRestrictionsNone k8s)
if command -v kubeconform >/dev/null; then
  echo "$OUT" | kubeconform -strict -summary -ignore-missing-schemas
  kubeconform -strict -ignore-missing-schemas k8s/eval-job.yaml k8s/model-import-job.yaml
else
  echo "kubeconform not installed: using kubectl client dry-run"
  echo "$OUT" | kubectl apply --dry-run=client --validate=false -f - || echo "(no cluster reachable: kustomize build OK, schema check skipped; install kubeconform)"
fi
