#!/usr/bin/env bash
# usage: scripts/smoke_test.sh [base_url]   default: port-forward svc/gateway (works without ingress)
set -euo pipefail
NS=idea-validator
BASE="${1:-}"
if [ -z "$BASE" ]; then
  kubectl -n $NS port-forward svc/gateway 18000:8000 >/dev/null 2>&1 & PF=$!
  trap 'kill $PF 2>/dev/null' EXIT; sleep 3; BASE=http://localhost:18000
fi
U="smoke$RANDOM@example.com"; P="Smoke-pass-123"
curl -fsS "$BASE/health" >/dev/null && echo "health ok"
curl -fsS -X POST "$BASE/auth/register" -H 'content-type: application/json' -d "{\"email\":\"$U\",\"password\":\"$P\"}" >/dev/null
TOKEN=$(curl -fsS -X POST "$BASE/auth/login" -H 'content-type: application/json' -d "{\"email\":\"$U\",\"password\":\"$P\"}" \
  | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("token") or d.get("access_token"))')
[ -n "$TOKEN" ] && echo "login ok"
RID=$(curl -fsS -X POST "$BASE/validate" -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"idea":"A CLI that turns meeting notes into Jira tickets","profile":{"goal":"side_project","hours_per_week":10}}' \
  | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("run_id") or d.get("id"))')
echo "run $RID"
for i in $(seq 1 60); do
  R=$(curl -fsS "$BASE/runs/$RID" -H "authorization: Bearer $TOKEN")
  if echo "$R" | grep -qiE '"(go|no_go|maybe|no-go)"|"verdict"'; then echo "SMOKE PASS: $R" | cut -c1-300; exit 0; fi
  sleep 3
done
echo "SMOKE FAIL: no result"; exit 1
