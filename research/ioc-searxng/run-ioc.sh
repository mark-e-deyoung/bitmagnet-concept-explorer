#!/usr/bin/env bash
# SOURCE-SAFE REFERENCE ONLY: actual BCE + pinned native SearXNG + fictional
# Bitmagnet/engine provider on Docker --internal. No host ports, no live sources.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
MODE="${1:?mode required: normal, json-disabled or engines-off}"
case "$MODE" in normal|json-disabled|engines-off) ;; *) echo "unsupported mode" >&2; exit 2;; esac
SEARX='ghcr.io/searxng/searxng:2026.10.30-1cd13d98d@sha256:f1bbc31c7bef7a7d8dd2b105c8397eb7dea1eeb7eceebdd45c0c29aef38c0c91'
BUILDER='golang:1.27.1-bookworm@sha256:8d48e12ec56735e9358640898b9d9b9fcca110612ed8a5567438c0a1baa24e66'
RUN="${GITHUB_RUN_ID:-local-$$}"
NETWORK="bce-ioc-r062-${RUN}-${MODE}"
BCE_NAME="bce-ioc-r062-${RUN}-${MODE}"
MOCK_NAME="mock-ioc-r062-${RUN}-${MODE}"
SEARX_NAME="searx-ioc-r062-${RUN}-${MODE}"
BCE_IMAGE="bce-ioc-r062:source-safe-${MODE}"
LOG_DIR="${RUNNER_TEMP:-/tmp}/bce-ioc-r062-${MODE}"
mkdir -p "$LOG_DIR"
cleanup() {
  local status="$?"
  trap - EXIT
  for n in "$BCE_NAME" "$MOCK_NAME" "$SEARX_NAME"; do
    docker logs --tail 200 "$n" >"$LOG_DIR/${n}.log" 2>&1 || true
    docker rm -f "$n" >/dev/null 2>&1 || true
  done
  docker network rm "$NETWORK" >/dev/null 2>&1 || true
  rm -f "$LOG_DIR/fixture-auth-password"
  if [[ "$status" -ne 0 ]]; then
    echo "R062_${MODE}_FAIL_FIRST_ERROR_RETENTION" >&2
    for f in "$LOG_DIR"/*.log; do
      [[ -f "$f" ]] && tail -n 40 "$f" >&2
    done
  fi
  exit "$status"
}
trap cleanup EXIT

# Dependency/image acquisition happens before the network-contained experiment.
docker pull "$BUILDER"
docker pull "$SEARX"
git rev-parse HEAD | tee "$LOG_DIR/source-sha.txt"
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$BUILDER" | tee "$LOG_DIR/builder.txt"
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$SEARX" | tee "$LOG_DIR/searxng.txt"
python3 - <<'PY'
import ast
from pathlib import Path
for name in ("mock_provider.py", "assert_ioc.py"):
    ast.parse((Path("research/ioc-searxng") / name).read_text(encoding="utf-8"))
print("IOC_SOURCE_PYTHON_SYNTAX_PASS")
PY

# Docker builds the *actual* source under no build-stage network access.
docker build --network none --pull=false \
  --build-arg "SOURCE_REVISION=$(git rev-parse HEAD)" \
  --build-arg "RELEASE_VERSION=0.0.0-rdte" \
  -f Containerfile -t "$BCE_IMAGE" .
docker image inspect --format '{{.Id}} {{index .Config.Labels "org.opencontainers.image.revision"}}' "$BCE_IMAGE"

docker network create --internal "$NETWORK"
[[ "$(docker network inspect -f '{{.Internal}}' "$NETWORK")" == "true" ]] ||
  { echo 'network not internally isolated' >&2; exit 1; }

SETTINGS="$ROOT/research/ioc-searxng/settings-enabled.yml"
BCE_SEARXNG_URL='http://searxng:8080/search'
if [[ "$MODE" == "engines-off" ]]; then
  SETTINGS="$ROOT/research/ioc-searxng/settings-off.yml"
  BCE_SEARXNG_URL=''
fi
if [[ "$MODE" == "json-disabled" ]]; then
  SETTINGS="$LOG_DIR/settings-json-disabled.yml"
  sed 's/formats: \[html, json\]/formats: [html]/' \
    "$ROOT/research/ioc-searxng/settings-enabled.yml" >"$SETTINGS"
  grep -Fqx '  formats: [html]' "$SETTINGS"
  ! grep -Fqx '  formats: [html, json]' "$SETTINGS"
fi

docker run -d --name "$MOCK_NAME" --network "$NETWORK" --network-alias mock \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v "$ROOT/research/ioc-searxng/mock_provider.py:/fixture/mock_provider.py:ro" \
  --entrypoint python3 "$SEARX" /fixture/mock_provider.py >/dev/null
MOCK_IP="$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$MOCK_NAME")"
python3 - "$MOCK_IP" <<'PY'
import ipaddress,sys
ip=ipaddress.ip_address(sys.argv[1])
assert ip.version == 4 and ip.is_private and not ip.is_loopback
print("IOC_PRIVATE_MOCK_IP_VERIFIED")
PY

# Generated public test credential; never a deployable secret.
SECRET_FILE="$LOG_DIR/fixture-auth-password"
printf '%s\n' 'fixture-password-long-rdte' > "$SECRET_FILE"
chmod 0444 "$SECRET_FILE"

docker run -d --name "$BCE_NAME" --network "$NETWORK" --network-alias bce \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  -e BCE_LISTEN='0.0.0.0:3086' \
  -e BCE_AUTH_USER='fixture-user' \
  -e BCE_AUTH_PASSWORD_FILE='/run/secrets/bce-auth-password' \
  -v "$SECRET_FILE:/run/secrets/bce-auth-password:ro" \
  -e BCE_BITMAGNET_GRAPHQL="http://${MOCK_IP}:8091/graphql" \
  -e "BCE_SEARXNG_URL=$BCE_SEARXNG_URL" \
  "$BCE_IMAGE" >/dev/null

docker run -d --name "$SEARX_NAME" --network "$NETWORK" --network-alias searxng \
  --security-opt no-new-privileges \
  -e FORCE_OWNERSHIP=false \
  -e "IOC_TEST_MODE=$MODE" \
  -v "$SETTINGS:/etc/searxng/settings.yml:ro" \
  -v "$ROOT/research/ioc-searxng/assert_ioc.py:/fixture/assert_ioc.py:ro" \
  "$SEARX" >/dev/null

# All three containers must be isolated and have no host port allocations.
for n in "$MOCK_NAME" "$BCE_NAME" "$SEARX_NAME"; do
  [[ "$(docker inspect --format '{{json .HostConfig.PortBindings}}' "$n")" == "{}" ]] ||
    { echo "unexpected published host port on $n" >&2; exit 1; }
  [[ "$(docker inspect --format '{{.HostConfig.NetworkMode}}' "$n")" == "$NETWORK" ]] ||
    { echo "container is not on the isolated network: $n" >&2; exit 1; }
done
echo "IOC_DOCKER_INTERNAL_NO_HOST_PORTS_PASS"
# Independently verify the credential mount and absence of an inline password.
docker inspect "$BCE_NAME" | python3 -c 'import json,sys; c=json.load(sys.stdin)[0]; m=[m for m in c["Mounts"] if m["Destination"]=="/run/secrets/bce-auth-password"]; assert len(m)==1 and m[0]["RW"] is False; e=c["Config"]["Env"]; assert "BCE_AUTH_PASSWORD_FILE=/run/secrets/bce-auth-password" in e; assert not any(v.startswith("BCE_AUTH_PASSWORD=") for v in e); assert c["HostConfig"]["ReadonlyRootfs"]; print("IOC_READONLY_FILE_AUTH_MOUNT_NO_INLINE_PASSWORD_PASS")'

# Actual hosted black-box test, executed from *inside* the isolated network.
docker exec "$SEARX_NAME" python3 /fixture/assert_ioc.py | tee "$LOG_DIR/acceptance.log"
printf '%s\n' "IOC_R062_${MODE}_HOSTED_PASS"
