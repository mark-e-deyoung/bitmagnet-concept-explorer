#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
IMAGE='ghcr.io/searxng/searxng:2026.11.23-a7163d091@sha256:a7fc607aa6723f5a8982105bcc5ffba4d1b9fc7c6922a31a88d6e4cba49ef12a'
cleanup() {
  exit_status="$?"
  set +e
  docker logs cqp-searxng >"${RUNNER_TEMP:-/tmp}/cqp-searxng.log" 2>&1
  docker logs mock-bce >"${RUNNER_TEMP:-/tmp}/cqp-mock-bce.log" 2>&1
  docker rm -f cqp-searxng mock-bce >/dev/null 2>&1
  if [ "$exit_status" -ne 0 ]; then
    echo "CQP first-failure diagnostic: SearXNG container" >&2
    sed -n "1,140p" "${RUNNER_TEMP:-/tmp}/cqp-searxng.log" >&2
    echo "CQP first-failure diagnostic: mock BCE container" >&2
    sed -n "1,100p" "${RUNNER_TEMP:-/tmp}/cqp-mock-bce.log" >&2
  fi
  docker network rm cqp-offline-rdte >/dev/null 2>&1
  exit "$exit_status"
}
trap cleanup EXIT

docker pull "$IMAGE"
docker image inspect "$IMAGE" --format 'pinned_image_id={{.Id}}'
docker network create --internal cqp-offline-rdte
docker run -d --name mock-bce --network cqp-offline-rdte --read-only --security-opt no-new-privileges --cap-drop ALL \
  -v "$PWD/research/cqp-searxng/mock_bce.py:/fixture/mock_bce.py:ro" \
  --entrypoint python3 "$IMAGE" /fixture/mock_bce.py

docker run -d --name cqp-searxng --network cqp-offline-rdte --security-opt no-new-privileges \
  -e FORCE_OWNERSHIP=false \
  -v "$PWD/research/cqp-searxng/settings.yml:/etc/searxng/settings.yml:ro" \
  -v "$PWD/research/cqp-searxng/assert_rdte.py:/fixture/assert_rdte.py:ro" "$IMAGE"
docker exec cqp-searxng python3 /fixture/assert_rdte.py
mock_log="$(docker logs mock-bce 2>&1)"
if ! grep -q 'CQP_MOCK_REQUEST path=/search' <<<"$mock_log"; then
  echo "ERROR: synthetic mock never observed a search" >&2
  exit 1
fi
if grep -Eiq 'api[_-]?key|infohash|private[_-]?hash' <<<"$mock_log"; then
  echo "ERROR: private or secret-like data in mock logs" >&2
  exit 1
fi
printf 'PASS: isolated one-engine request and no sensitive mock log content\n'
