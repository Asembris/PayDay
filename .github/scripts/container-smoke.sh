#!/usr/bin/env bash
# Runtime assurance for the production image: hardened run flags, health, single origin,
# authorization boundaries, non-root identity, read-only root and a ledger that survives restart.
# Usage: container-smoke.sh <image> [host-port]
set -euo pipefail
image=${1:?image}
port=${2:-18000}
name=payday-smoke-$$
volume=payday-smoke-data-$$
base=http://127.0.0.1:$port
export MSYS_NO_PATHCONV=1

cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; docker volume rm "$volume" >/dev/null 2>&1 || true; }
trap cleanup EXIT

start() {
  local internal=${1:-8000}
  local -a env_args=()
  if [[ $# -gt 0 ]]; then env_args=(-e "PORT=$internal"); fi
  docker run -d --name "$name" "${env_args[@]}" -p "127.0.0.1:$port:$internal" --read-only --tmpfs /tmp \
    --cap-drop ALL --security-opt no-new-privileges -v "$volume:/var/lib/payday" "$image" >/dev/null
}
wait_healthy() {
  for _ in $(seq 1 60); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' "$name")" = healthy ] && return 0
    sleep 1
  done
  docker logs "$name"; echo "container never became healthy" >&2; return 1
}
expect() { # expect <status> <method> <path> [curl args...]
  local want=$1 method=$2 path=$3; shift 3
  local got; got=$(curl -s -w '\n%{http_code}' -X "$method" "$@" "$base$path" | tail -n 1)
  if [ "$got" != "$want" ]; then echo "FAIL $method $path: $got, expected $want" >&2; return 1; fi
  echo "ok   $method $path -> $got"
}

start
wait_healthy
expect 200 GET /api/health
expect 200 GET /
expect 200 GET /api/cases
expect 200 GET /api/investigations/recorded
docker exec "$name" python -c '
import json, urllib.request
with urllib.request.urlopen("http://127.0.0.1:8000/api/investigations/availability", timeout=5) as r:
    if json.load(r) != {"reads": False, "investigations": False}:
        raise SystemExit("Expected recorded-only mode")
'
echo "ok   no live features advertised without credentials"
expect 401 GET /api/evidence/live/markets/SOL
expect 401 POST /api/investigations -H 'content-type: application/json' -d '{"case_id":"jip8-tiprouter-rent-2024"}'
[[ "$(curl -s "$base/")" == *'<div id="root">'* ]]
echo "ok   production frontend served from the API origin"

[ "$(docker exec "$name" id -u)" = 10001 ]
echo "ok   runs as uid 10001"
if docker exec "$name" sh -c 'touch /app/probe' 2>/dev/null; then echo "FAIL root filesystem writable" >&2; exit 1; fi
echo "ok   root filesystem read-only"

id=$(docker exec "$name" python -m payday.agent.deployment \
  --new-ledger /var/lib/payday/deployment.sqlite3 --authorize-budget-usd 1)
[ ${#id} -eq 32 ]
echo "ok   deployment ledger provisioned on the volume"
docker rm -f "$name" >/dev/null
start 10000
wait_healthy
expect 200 GET /api/health
docker exec "$name" test -s /var/lib/payday/deployment.sqlite3
echo "ok   ledger persisted across container replacement"
if docker exec "$name" python -m payday.agent.deployment \
  --new-ledger /var/lib/payday/deployment.sqlite3 --authorize-budget-usd 1 >/dev/null 2>&1; then
  echo "FAIL existing ledger was re-provisioned" >&2; exit 1
fi
echo "ok   existing ledger cannot be re-provisioned"
echo "Container smoke test passed"
