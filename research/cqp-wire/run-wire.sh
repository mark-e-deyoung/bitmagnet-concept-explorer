#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
IMAGE='ghcr.io/searxng/searxng:2026.11.23-a7163d091@sha256:a7fc607aa6723f5a8982105bcc5ffba4d1b9fc7c6922a31a88d6e4cba49ef12a'
cleanup() {
  status=$?
  set +e
  docker logs cqp-wire-searxng >"${RUNNER_TEMP:-/tmp}/cqp-wire-searxng.log" 2>&1
  docker logs cqp-wire-echo >"${RUNNER_TEMP:-/tmp}/cqp-wire-echo.log" 2>&1
  if [[ "$status" -ne 0 ]]; then
    echo "SEARXNG FIRST FAILURE:" >&2
    tail -100 "${RUNNER_TEMP:-/tmp}/cqp-wire-searxng.log" >&2
    echo "ECHO FIRST FAILURE:" >&2
    tail -70 "${RUNNER_TEMP:-/tmp}/cqp-wire-echo.log" >&2
  fi
  docker rm -f cqp-wire-searxng cqp-wire-echo >/dev/null 2>&1
  docker network rm cqp-wire-offline >/dev/null 2>&1
  exit "$status"
}
trap cleanup EXIT

docker pull "$IMAGE"
docker image inspect "$IMAGE" --format 'pinned_image_id={{.Id}}'
docker network create --internal cqp-wire-offline
docker run -d --name cqp-wire-echo --network cqp-wire-offline --network-alias wire-echo \
  --read-only --security-opt no-new-privileges --cap-drop ALL \
  -v "$PWD/research/cqp-wire/mock_wire.py:/fixture/mock_wire.py:ro" \
  --entrypoint python3 "$IMAGE" /fixture/mock_wire.py
docker run -d --name cqp-wire-searxng --network cqp-wire-offline \
  --security-opt no-new-privileges -e FORCE_OWNERSHIP=false \
  -v "$PWD/research/cqp-wire/settings.yml:/etc/searxng/settings.yml:ro" \
  -v "$PWD/research/cqp-wire/assert_wire.py:/fixture/assert_wire.py:ro" \
  "$IMAGE"
# Fail first on fixture wiring, rather than mislabeling a wiring error as engine behavior.
docker exec cqp-wire-searxng python3 -c "import urllib.request; assert urllib.request.urlopen('http://wire-echo:8093/witness', timeout=5).status == 200"
docker exec cqp-wire-searxng python3 /fixture/assert_wire.py
