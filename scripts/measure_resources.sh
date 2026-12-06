#!/usr/bin/env bash
# Records `kubectl top pods` into docs/resources.md (run under load, e.g. after smoke_test). Needs metrics-server (k3s ships it).
set -euo pipefail
. "$(dirname "$0")/lib.sh"
{
  echo; echo "## $(date -u +%FT%TZ) (measured)"; echo '```'
  kubectl -n $NS top pods; echo '```'
} >> "$ROOT/docs/resources.md"
tail -30 "$ROOT/docs/resources.md"
