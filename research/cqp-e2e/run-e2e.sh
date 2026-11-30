#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
SEARX='ghcr.io/searxng/searxng:2026.11.23-a7163d091@sha256:a7fc607aa6723f5a8982105bcc5ffba4d1b9fc7c6922a31a88d6e4cba49ef12a'
BCE='cqp-bce-e2e:research'
cleanup() {
  code="$?"; set +e
  for container in cqp-searxng cqp-bce cqp-graphql; do
    docker logs "$container" >"${RUNNER_TEMP:-/tmp}/${container}.log" 2>&1
    if [ "$code" -ne 0 ]; then
      echo "CQP RDTE failure diagnostics for $container" >&2
      sed -n '1,130p' "${RUNNER_TEMP:-/tmp}/${container}.log" >&2
    fi
    docker rm -f "$container" >/dev/null 2>&1
  done
  docker network rm cqp-bce-private-rdte >/dev/null 2>&1
  exit "$code"
}
trap cleanup EXIT

# Small source-only regression before costly Docker image builds.
python3 -m unittest discover -s research/cqp-e2e -p "test_*.py" -v

docker pull "$SEARX"
# The actual BCE app container is assembled from the immutable checked-out PR head.
docker build --file Containerfile --build-arg RELEASE_VERSION="$(cat VERSION)" --build-arg SOURCE_REVISION="$(git rev-parse HEAD)" -t "$BCE" .
docker image inspect "$BCE" --format 'qualified_BCE_image_id={{.Id}}'
docker network create --internal cqp-bce-private-rdte

docker run -d --name cqp-graphql --network cqp-bce-private-rdte --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v "$PWD/research/cqp-e2e/mock_graphql.py:/fixture/mock_graphql.py:ro" \
  --entrypoint python3 "$SEARX" /fixture/mock_graphql.py
MOCK_IP="$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' cqp-graphql)"
if [[ ! "$MOCK_IP" =~ ^172\.|^10\.|^192\.168\. ]]; then
  echo 'Mock GraphQL has no private network address' >&2
  exit 1
fi

docker run -d --name cqp-bce --network cqp-bce-private-rdte --read-only --cap-drop ALL --security-opt no-new-privileges \
  -e BCE_LISTEN='0.0.0.0:3086' \
  -e BCE_AUTH_USER='fixture-user' \
  -e BCE_AUTH_PASSWORD='fixture-password-long-2026' \
  -e BCE_BITMAGNET_GRAPHQL="http://${MOCK_IP}:8091/graphql" \
  -e BCE_CQP_LOCAL_SEARCH_ENABLED='true' \
  -e BCE_CQP_PRIVATE_UI_BASE_URL='https://bce.local/' \
  "$BCE"

docker run -d --name cqp-searxng --network cqp-bce-private-rdte --security-opt no-new-privileges \
  -e FORCE_OWNERSHIP=false \
  -v "$PWD/research/cqp-e2e/settings.yml:/etc/searxng/settings.yml:ro" \
  -v "$PWD/research/cqp-e2e/assert_e2e.py:/fixture/assert_e2e.py:ro" "$SEARX"
# All client traffic stays inside the hermetic Docker network; no host port exists.
docker exec cqp-searxng python3 /fixture/assert_e2e.py
if ! docker logs cqp-graphql | grep -q GRAPHQL_FIXTURE_REQUEST; then
  echo 'Actual BCE failed to reach mock GraphQL provider' >&2
  exit 1
fi
printf 'PASS: full real Go BCE + pinned SearXNG + fake private GraphQL, no live corpus\n'
