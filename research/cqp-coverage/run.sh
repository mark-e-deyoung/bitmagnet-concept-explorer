#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
IMAGE='ghcr.io/searxng/searxng:2026.11.23-a7163d091@sha256:a7fc607aa6723f5a8982105bcc5ffba4d1b9fc7c6922a31a88d6e4cba49ef12a'
EVIDENCE="${RUNNER_TEMP:-/tmp}/cqp-q2"
mkdir -p "$EVIDENCE"
cleanup() {
  code=$?
  set +e
  docker logs fixture-coverage >"$EVIDENCE/fixture.log" 2>&1
  docker logs cqp-q2 >"$EVIDENCE/last-container.log" 2>&1
  docker rm -f cqp-q2 fixture-coverage >/dev/null 2>&1
  docker network rm cqp-q2-internal >/dev/null 2>&1
  exit "$code"
}
trap cleanup EXIT
git rev-parse HEAD >"$EVIDENCE/source.txt"
docker pull "$IMAGE"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' >"$EVIDENCE/image.txt"
docker network create --internal cqp-q2-internal
test "$(docker network inspect cqp-q2-internal --format '{{.Internal}}')" = true
docker run -d --name fixture-coverage --network cqp-q2-internal --read-only --security-opt no-new-privileges --cap-drop ALL \
  -v "$PWD/research/cqp-coverage/fixture.py:/fixture/fixture.py:ro" \
  --entrypoint python3 "$IMAGE" /fixture/fixture.py
for case in both-hit mixed-empty both-empty mixed-503 mixed-malformed both-failed duplicate selected-only; do
  # Fresh metasearch process per case: failure suspension must not confound comparison.
  docker run -d --name cqp-q2 --network cqp-q2-internal --security-opt no-new-privileges \
    -e FORCE_OWNERSHIP=false \
    -v "$PWD/research/cqp-coverage/settings.yml:/etc/searxng/settings.yml:ro" \
    -v "$PWD/research/cqp-coverage/assert_coverage.py:/fixture/assert_coverage.py:ro" "$IMAGE"
  docker exec cqp-q2 python3 /fixture/assert_coverage.py "$case" | tee -a "$EVIDENCE/results.jsonl"
  docker logs cqp-q2 >"$EVIDENCE/$case.log" 2>&1
  docker rm -f cqp-q2 >/dev/null
done
echo 'CQP_Q2_COVERAGE_PASS=1 cases=8 external_provider_requests=0'
