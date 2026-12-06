#!/usr/bin/env bash
# usage: scripts/check_eval.sh [results.json]  - default: last JSON line of `kubectl logs job/eval`.
# Fails if any metric in eval/baseline.json drops more than TOL (default 0.02) below baseline.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
TOL="${TOL:-0.02}"
if [ -n "${1:-}" ]; then cp "$1" /tmp/eval_cur.json
else
  kubectl -n $NS wait --for=condition=complete job/eval --timeout=900s
  kubectl -n $NS logs job/eval | grep '^{' | tail -1 > /tmp/eval_cur.json
fi
python3 - "$ROOT/eval/baseline.json" /tmp/eval_cur.json "$TOL" <<'PY'
import json, sys
base, cur = (json.load(open(p)) for p in sys.argv[1:3]); tol = float(sys.argv[3])
base, cur = base.get("metrics", base), cur.get("metrics", cur)
bad = {k: (v, cur.get(k)) for k, v in base.items()
       if isinstance(v, (int, float)) and (not isinstance(cur.get(k), (int, float)) or cur[k] < v - tol)}
for k, v in base.items(): print(f"{k}: baseline={v} current={cur.get(k)}")
print("EVAL FAIL (regression):", bad) if bad else print("EVAL PASS")
sys.exit(1 if bad else 0)
PY
