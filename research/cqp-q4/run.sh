#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
IMAGE='ghcr.io/searxng/searxng:2026.11.23-a7163d091@sha256:a7fc607aa6723f5a8982105bcc5ffba4d1b9fc7c6922a31a88d6e4cba49ef12a'
EVIDENCE="${RUNNER_TEMP:-/tmp}/cqp-q5"
mkdir -p "$EVIDENCE"
cleanup() {
  code=$?
  set +e
  docker logs fixture-coverage >"$EVIDENCE/fixture.log" 2>&1
  docker logs fixture-guard >"$EVIDENCE/guard.jsonl" 2>&1
  docker logs cqp-q4 >"$EVIDENCE/last-container.log" 2>&1
  docker rm -f cqp-q4 fixture-guard fixture-coverage >/dev/null 2>&1
  docker network rm cqp-q4-internal >/dev/null 2>&1
  exit "$code"
}
trap cleanup EXIT
git rev-parse HEAD >"$EVIDENCE/source.txt"
export Q5_RUN_ID="${GITHUB_RUN_ID:?}/${GITHUB_RUN_ATTEMPT:?}/${GITHUB_SHA:?}"
python3 -B research/cqp-q5/verify.py build "$Q5_RUN_ID" "$GITHUB_SHA" "$EVIDENCE/plan.json"
export Q5_PLAN_SHA256="$(sha256sum "$EVIDENCE/plan.json" | cut -d" " -f1)"
sha256sum research/cqp-coverage/{fixture.py,settings.yml,assert_coverage.py} research/cqp-q4/{guard.py,run.sh} >"$EVIDENCE/hashes.txt"
python3 -B research/cqp-q4/guard.py --selftest | tee "$EVIDENCE/shape-controls.txt"
# Reuse exact Q2 settings except for routing the two owned fixture requests through the validator.
sed 's@http://fixture-coverage:8090/\(alpha\|beta\)?@http://fixture-guard:8091/\1?@g' research/cqp-coverage/settings.yml >"$EVIDENCE/settings.yml"
test "$(grep -c 'search_url: http://fixture-guard:8091/' "$EVIDENCE/settings.yml")" = 2
docker pull "$IMAGE"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' >"$EVIDENCE/image.txt"
docker network create --internal cqp-q4-internal
test "$(docker network inspect cqp-q4-internal --format '{{.Internal}}')" = true
docker run -d --name fixture-coverage --network cqp-q4-internal --read-only --security-opt no-new-privileges --cap-drop ALL \
  -v "$PWD/research/cqp-coverage/fixture.py:/fixture/fixture.py:ro" \
  --entrypoint python3 "$IMAGE" /fixture/fixture.py
docker run -d --name fixture-guard --network cqp-q4-internal --read-only --security-opt no-new-privileges --cap-drop ALL \
  -e Q5_RUN_ID -e Q5_PLAN_SHA256 \
  -v "$PWD/research/cqp-q4/guard.py:/fixture/guard.py:ro" \
  --entrypoint python3 "$IMAGE" /fixture/guard.py
passed=0
failed=0
for case in both-hit mixed-empty both-empty mixed-503 mixed-malformed both-failed duplicate selected-only; do
  docker run -d --name cqp-q4 --network cqp-q4-internal --security-opt no-new-privileges \
    -e FORCE_OWNERSHIP=false -e Q5_RUN_ID -e Q5_PLAN_SHA256 \
    -v "$EVIDENCE/settings.yml:/etc/searxng/settings.yml:ro" \
    -v "$PWD/research/cqp-coverage/assert_coverage.py:/fixture/assert_coverage.py:ro" "$IMAGE"
  if docker exec cqp-q4 python3 /fixture/assert_coverage.py "$case" 2>&1 | tee -a "$EVIDENCE/results.jsonl"; then
    passed=$((passed+1))
    printf "%s PASS\n" "$case" | tee -a "$EVIDENCE/verdicts.txt"
  else
    failed=$((failed+1))
    printf "%s FAIL\n" "$case" | tee -a "$EVIDENCE/verdicts.txt"
  fi
  docker logs cqp-q4 >"$EVIDENCE/$case.log" 2>&1
  docker rm -f cqp-q4 >/dev/null
done
docker logs fixture-guard >"$EVIDENCE/guard.jsonl" 2>&1
python3 - "$EVIDENCE/guard.jsonl" <<'PY'
import json,sys
rows=[json.loads(line) for line in open(sys.argv[1]) if line.startswith("{")]
assert len(rows)==15, rows
assert len({(r["case"],r["engine"]) for r in rows})==15
rejected={(r["case"],r["engine"],r["source_status"],r["verdict"],r["relay_status"]) for r in rows if r["relay_status"]!=200}
assert rejected=={("mixed-malformed","beta",200,"invalid_response",502),("mixed-503","beta",503,"source_error",502),("both-failed","alpha",503,"source_error",502),("both-failed","beta",503,"source_error",502)},rejected
assert all(r["scope"]=="owned_fixture_response_only" and len(r["body_sha256"])==64 for r in rows)
print("Q4_SOURCE_WITNESS=15 validated=11 rejected=4")
PY
printf 'CQP_Q4_CASES passed=%s failed=%s external_provider_requests=0\n' "$passed" "$failed"
test "$passed" = 8
test "$failed" = 0
echo 'CQP_Q4_OWNED_SOURCE_VALIDATION_PASS=1'
python3 -B research/cqp-q5/verify.py verify "$Q5_RUN_ID" "$GITHUB_SHA" "$EVIDENCE/plan.json" "$EVIDENCE/guard.jsonl" "$EVIDENCE/results.jsonl" | tee "$EVIDENCE/reconciliation.jsonl"
