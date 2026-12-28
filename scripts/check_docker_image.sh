#!/usr/bin/env bash
# Prove that a built image works: the regression gate passes inside it, and the
# API can evaluate, save and read back a result as a non-root user.
# Usage: scripts/check_docker_image.sh [IMAGE]
set -euo pipefail
image="${1:-sentinel-rag:latest}"
cd "$(dirname "$0")/.."

test "$(docker run --rm --entrypoint id "$image" -u)" != 0

docker run --rm --entrypoint sh -v "$PWD/experiments/results:/app/experiments/results:ro" "$image" -c '
  sentinel evaluate --config configs/experiments/baseline.yaml --with-attacks --no-save --out /tmp/candidate.json >/dev/null
  sentinel gate --baseline experiments/results/baseline_v2.json --candidate /tmp/candidate.json'

container="$(docker run --rm -d -p 127.0.0.1::8000 --entrypoint uvicorn "$image" sentinel.api.main:app --host 0.0.0.0 --port 8000)"
trap 'docker stop "$container" >/dev/null' EXIT
url="http://$(docker port "$container" 8000)"
curl --silent --fail --retry 20 --retry-delay 1 --retry-all-errors "$url/health" >/dev/null
id="$(curl --silent --fail "$url/evaluations" -H 'content-type: application/json' \
  -d '{"config_path": "configs/experiments/baseline.yaml"}' | python3 -c 'import json, sys; print(json.load(sys.stdin)["experiment_id"])')"
curl --silent --fail "$url/evaluations/$id" >/dev/null
echo "Image $image works: gate passed, API evaluated and returned $id"
