#!/usr/bin/env bash
# bad image -> rollout fails -> undo. maxUnavailable=0 means old pods keep serving throughout.
set -uo pipefail
NS=idea-validator; D=${1:-gateway}
kubectl -n $NS set image deploy/$D $D=idea/$D:does-not-exist
if kubectl -n $NS rollout status deploy/$D --timeout=60s; then echo "unexpected success"; exit 1; fi
echo "--- rollout failed as expected; pods:"; kubectl -n $NS get pods -l app=$D
kubectl -n $NS rollout undo deploy/$D
kubectl -n $NS rollout status deploy/$D --timeout=120s && echo "ROLLBACK OK"
kubectl -n $NS rollout history deploy/$D
