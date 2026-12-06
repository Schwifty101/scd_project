#!/usr/bin/env bash
# Non-tools pods must NOT reach the internet; the tools pod (M5, only egress point) must. Prints PASS/FAIL, exit 1 on any FAIL.
NS=idea-validator
probe() { kubectl -n $NS exec deploy/$1 -- python -c "import urllib.request as u; u.urlopen('https://example.com', timeout=5); print('reachable')" 2>&1; }
rc=0
for s in gateway orchestrator kb scorer validators ideation critic; do
  if probe $s | grep -q reachable; then echo "FAIL: $s reached the internet"; rc=1; else echo "PASS: $s blocked from internet (egress denied)"; fi
done
if probe tools | grep -q reachable; then echo "PASS: tools (M5) reaches the internet"; else echo "FAIL: tools cannot reach the internet"; rc=1; fi
exit $rc
