#!/usr/bin/env bash
# non-tools pod must NOT reach the internet; tools pod must.
NS=idea-validator
probe() { kubectl -n $NS exec deploy/$1 -- python -c "import urllib.request as u; u.urlopen('https://example.com', timeout=5); print('reachable')" 2>&1; }
rc=0
if probe kb | grep -q reachable; then echo "FAIL: kb reached internet"; rc=1; else echo "PASS: kb blocked from internet"; fi
if probe tools | grep -q reachable; then echo "PASS: tools reaches internet"; else echo "FAIL: tools cannot reach internet"; rc=1; fi
exit $rc
