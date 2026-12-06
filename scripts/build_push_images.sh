#!/usr/bin/env bash
# usage: scripts/build_push_images.sh <tag>   (builds every image from repo root, pushes to localhost:5001)
set -euo pipefail
. "$(dirname "$0")/lib.sh"; cd "$ROOT"
TAG="${1:?usage: $0 <tag>}"
for s in $IMAGES; do
  f="$(dockerfile "$s")"
  [ -f "$f" ] || { echo "skip $s: $f missing"; continue; }
  docker build -f "$f" -t "$REG_HOST/idea/$s:$TAG" .
  docker push "$REG_HOST/idea/$s:$TAG"
done
