#!/usr/bin/env bash
# Public, hermetic Bitmagnet v0.10.1 -> BCE -> SearXNG qualification.
# Never starts a DHT worker, tracker, peer or real media transfer.
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
: "${RUNNER_TEMP:=/tmp}"
NETWORK="cqp-real-0101-private"
PG="cqp-real-postgres"
BM="cqp-real-bitmagnet"
BCE="cqp-bce"
SEARX="cqp-searxng"
BCE_IMAGE="cqp-bce-real-0101:research"
POSTGRES_IMAGE="postgres:17.11-bookworm@sha256:665dc7b37ac52a17e298511414c21d23ffa4e6a6ef6225b3e5d59c7afb35e994"
BM_IMAGE="ghcr.io/bitmagnet-io/bitmagnet:v0.10.1@sha256:b6373349a30193b436ce6b05e21f91aa4934074268105dded1f3b065b8c86f19"
SEARX_IMAGE="ghcr.io/searxng/searxng:2026.11.23-a7163d091@sha256:a7fc607aa6723f5a8982105bcc5ffba4d1b9fc7c6922a31a88d6e4cba49ef12a"
cleanup() {
  status="$?"; trap - EXIT; set +e
  for name in "$SEARX" "$BCE" "$BM" "$PG"; do
    docker logs "$name" >"$RUNNER_TEMP/cqp-real-0101-$name.log" 2>&1
    if [ "$status" -ne 0 ]; then
      printf '=== DIAGNOSTIC %s ===\n' "$name" >&2
      tail -n 95 "$RUNNER_TEMP/cqp-real-0101-$name.log" >&2
    fi
    docker rm -f "$name" >/dev/null 2>&1
  done
  docker network rm "$NETWORK" >/dev/null 2>&1
  exit "$status"
}
trap cleanup EXIT

# Catch malformed host-visible fixtures before pulling large images.
python3 -m unittest discover -s research/cqp-real-v0101 -p 'test_*.py' -v
python3 -m py_compile research/cqp-real-v0101/verify.py
bash -n research/cqp-real-v0101/run-real.sh

printf 'CQP_REAL_SOURCE=%s\n' "$(git rev-parse HEAD)"
for image in "$POSTGRES_IMAGE" "$BM_IMAGE" "$SEARX_IMAGE"; do
  docker pull --quiet "$image" >/dev/null
  printf 'CQP_IMAGE_PIN=%s\n' "$(docker image inspect "$image" --format '{{index .RepoDigests 0}}')"
done
docker network create --internal "$NETWORK" >/dev/null
# Nothing publishes an address or host port; the only inbound test client is
# a Python probe running inside SearXNG's own container network namespace.
docker run -d --name "$PG" --network "$NETWORK" \
  --security-opt no-new-privileges --shm-size 512m \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=synthetic-fixture-password \
  -e POSTGRES_DB=bitmagnet "$POSTGRES_IMAGE" >/dev/null
ready=0
for _ in $(seq 1 45); do
  if docker exec "$PG" pg_isready -U postgres -d bitmagnet >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
[ "$ready" = 1 ] || { echo 'Postgres readiness failed' >&2; exit 1; }

docker run -d --name "$BM" --network "$NETWORK" --cap-drop ALL \
  --security-opt no-new-privileges \
  -e POSTGRES_HOST="$PG" -e POSTGRES_PASSWORD=synthetic-fixture-password \
  -e POSTGRES_DB=bitmagnet -e TMDB_ENABLED=false \
  "$BM_IMAGE" worker run --keys=http_server --keys=queue_server >/dev/null
BM_IP="$(docker inspect "$BM" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')"
case "$BM_IP" in 172.*|10.*|192.168.*) ;; *) echo 'Bitmagnet has no private address' >&2; exit 1;; esac

# Build exactly the checked-out PR head, including root unit tests/vet.
docker build -f Containerfile --build-arg SOURCE_REVISION="$(git rev-parse HEAD)" -t "$BCE_IMAGE" .
printf 'CQP_BCE_IMAGE_ID=%s\n' "$(docker image inspect "$BCE_IMAGE" --format '{{.Id}}')"

docker run -d --name "$BCE" --network "$NETWORK" --read-only \
  --cap-drop ALL --security-opt no-new-privileges \
  -e BCE_LISTEN=0.0.0.0:3086 -e BCE_AUTH_USER=fixture-user \
  -e BCE_AUTH_PASSWORD=fixture-password-long-2026 \
  -e BCE_BITMAGNET_GRAPHQL="http://${BM_IP}:3333/graphql" \
  -e BCE_CQP_LOCAL_SEARCH_ENABLED=true \
  -e BCE_CQP_PRIVATE_UI_BASE_URL=https://bce.local/ \
  "$BCE_IMAGE" >/dev/null

docker run -d --name "$SEARX" --network "$NETWORK" --security-opt no-new-privileges \
  -e FORCE_OWNERSHIP=false \
  -v "$PWD/research/cqp-e2e/settings.yml:/etc/searxng/settings.yml:ro" \
  -v "$PWD/fixtures/public-bitmagnet-rep.ndjson:/fixture/public-bitmagnet-rep.ndjson:ro" \
  -v "$PWD/research/cqp-real-v0101/verify.py:/fixture/verify.py:ro" \
  "$SEARX_IMAGE" >/dev/null
# The first read-only probes check readiness. The one synthetic write is to the
# disposable Bitmagnet /import API, never the real user database.
docker exec "$SEARX" python3 /fixture/verify.py
if [ "$#" -eq 1 ]; then
  docker cp "$1" "$SEARX:/fixture/r03-probe.py"
  docker exec "$SEARX" python3 /fixture/r03-probe.py
fi
printf 'CQP_REAL_BITMAGNET_V0101_PASS=1 DHT_WORKERS=0 EXTERNAL_SEARCH_ENGINES=0\n'
