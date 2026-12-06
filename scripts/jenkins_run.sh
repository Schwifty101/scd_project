#!/usr/bin/env bash
# usage: scripts/jenkins_run.sh <green|fail|deploy> [logfile]
#   green  = DEPLOY=false (test, build, push)   fail = FORCE_FAIL=true   deploy = full pipeline incl. cluster deploy
set -euo pipefail
LOG="${2:-}"; [ -z "$LOG" ] || LOG="$(cd "$(dirname "$LOG")" && pwd)/$(basename "$LOG")"
cd "$(dirname "$0")/../jenkins"
. ./.env
J=http://localhost:8081; JOB=job/idea-validator; A="admin:$JENKINS_ADMIN_PASSWORD"
case "${1:?green|fail|deploy}" in
  green)  P="DEPLOY=false&FORCE_FAIL=false";;
  fail)   P="DEPLOY=false&FORCE_FAIL=true";;
  deploy) P="DEPLOY=true&FORCE_FAIL=false";;
  *) echo "usage: $0 green|fail|deploy"; exit 2;;
esac
CJ=$(mktemp); trap 'rm -f $CJ' EXIT
CR=$(curl -fs -u "$A" -c $CJ "$J/crumbIssuer/api/json" | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d["crumbRequestField"]+":"+d["crumb"])')
N=$(curl -fs -u "$A" -b $CJ "$J/$JOB/api/json?tree=nextBuildNumber" | python3 -c 'import sys,json;print(json.load(sys.stdin)["nextBuildNumber"])')
curl -fs -u "$A" -b $CJ -H "$CR" -X POST "$J/$JOB/buildWithParameters?$P" -o /dev/null
echo "queued #$N ($1)"
until R=$(curl -fs -u "$A" "$J/$JOB/$N/api/json?tree=result,building" | python3 -c 'import sys,json;d=json.load(sys.stdin);print("" if d["building"] else d["result"])' 2>/dev/null) && [ -n "$R" ]; do sleep 5; done
echo "result: $R"
curl -fs -u "$A" "$J/$JOB/$N/wfapi/describe" | python3 -c 'import sys,json
for s in json.load(sys.stdin)["stages"]: print("  %-24s %s"%(s["name"],s["status"]))'
[ -z "$LOG" ] || curl -fs -u "$A" "$J/$JOB/$N/consoleText" > "$LOG"
echo "$J/$JOB/$N/"
