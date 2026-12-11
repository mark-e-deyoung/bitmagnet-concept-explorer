#!/usr/bin/env bash
# Public synthetic only. Upstream TrueNAS source render -> graph mount -> live Explorer API.
# Does not prove an admitted CPE snapshot, native Foundry apply, or physical TrueNAS.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APPS="$ROOT/truenas-apps"
APP="$APPS/ix-dev/community/bitmagnet-concept-explorer"
PIN="77058ecb5b28199f35150912cacb13283a6fb244"
RELEASE_VERSION="$(tr -d '\r\n' < "$ROOT/VERSION")"
IMAGE="ghcr.io/mark-e-deyoung/bitmagnet-concept-explorer:${RELEASE_VERSION}"
CATALOG_SOURCE_IMAGE="ghcr.io/mark-e-deyoung/bitmagnet-concept-explorer:0.0.1"
SOURCE_REVISION="$(git -C "$ROOT" rev-parse --verify HEAD)"
WORK="$(mktemp -d "$RUNNER_TEMP/bce-graph-mount-XXXXXX")"
TOKEN="$(basename "$WORK" | tr "[:upper:]" "[:lower:]" | tr -cd "[:alnum:]")"
PROJECT="bce-graph-mount-$TOKEN"
# TrueNAS ix-lib host-path validator admits /mnt/... only, not $RUNNER_TEMP.
GRAPH_DIR="/mnt/bce-graph-fixture-$TOKEN"
GRAPH_FILE="$GRAPH_DIR/graph.json"
AUTH_FILE="$GRAPH_DIR/password"
export GRAPH_FILE AUTH_FILE
COMPOSE="$WORK/rendered.yaml"
BASE_URL="http://127.0.0.1:3086"
export WORK APP
cleanup() {
  code=$?
  trap - EXIT
  if [[ -f "$COMPOSE" ]]; then
    docker compose -p "$PROJECT" -f "$COMPOSE" down -v --remove-orphans >/dev/null 2>&1 || true
  fi
  sudo rm -rf "$GRAPH_DIR"
  rm -rf "$WORK"
  exit "$code"
}
trap cleanup EXIT
test "$(git -C "$APPS" rev-parse HEAD)" = "$PIN" || { echo "Pinned upstream mismatch" >&2; exit 1; }
CATALOG_BEFORE="$(git -C "$ROOT" hash-object "$ROOT/ix-dev/community/bitmagnet-concept-explorer/ix_values.yaml")"
cp -a "$ROOT/ix-dev/community/bitmagnet-concept-explorer" "$APPS/ix-dev/community/"
sudo mkdir -p "$GRAPH_DIR"
sudo cp "$ROOT/fixtures/concept-graph.synthetic.json" "$GRAPH_FILE"
sudo chmod 755 "$GRAPH_DIR"
sudo chmod 644 "$GRAPH_FILE"
printf '%s\n' 'fixture-password-not-for-deployment' | sudo tee "$AUTH_FILE" >/dev/null
sudo chmod 440 "$AUTH_FILE"
sudo chown 65532:65532 "$AUTH_FILE"
export GRAPH_HASH="$(sha256sum "$GRAPH_FILE" | cut -d' ' -f1)"
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/python" -m pip install --disable-pip-version-check --quiet pyyaml
"$WORK/venv/bin/python" - <<'PY'
import os
from pathlib import Path
import yaml
base = Path(os.environ["APP"]) / "templates/test_values/loopback-published-values.yaml"
out = base.with_name("runtime-graph-values.yaml")
src = base.read_text(encoding="utf-8")
if "research_data:" in src:
    raise SystemExit("Unexpected research_data in immutable loopback fixture")
values = yaml.safe_load(src)
values["research_data"] = {
    "graph_file": os.environ["GRAPH_FILE"],
    "graph_sha256": os.environ["GRAPH_HASH"],
    "evidence_file": "",
    "evidence_sha256": "",
}
auth = values["explorer"]
legacy_password = auth.pop("auth_password")
base.with_name("runtime-no-auth-values.yaml").write_text(yaml.safe_dump(values))
auth["auth_password_file"] = os.environ["AUTH_FILE"]
out.write_text(yaml.safe_dump(values))
auth["auth_password"] = legacy_password
base.with_name("runtime-dual-auth-values.yaml").write_text(yaml.safe_dump(values))
PY
render() (
 cd "$APPS"
 "$WORK/venv/bin/python" .github/scripts/ci.py --app bitmagnet-concept-explorer \
   --train community --test-file "$1" --render-only=True --skip-metadata
)
for fixture in runtime-no-auth-values.yaml runtime-dual-auth-values.yaml; do
  if render "$fixture" >"$WORK/rejected.log" 2>&1; then
    echo "Ambiguous or absent authentication source unexpectedly rendered" >&2
    exit 1
  fi
  grep -q "Configure exactly one Explorer login password source" "$WORK/rejected.log"
done
render runtime-graph-values.yaml
cp "$APP/templates/rendered/docker-compose.yaml" "$COMPOSE"
# Bind the explicitly built disposable candidate to the historical chart's
# exact image slot. This does NOT modify the original iX catalog source or
# manufacture a registry RepoDigest; Foundry approval is still required.
export IMAGE CATALOG_SOURCE_IMAGE
"$WORK/venv/bin/python" - <<'PY'
import os,yaml
from pathlib import Path
path=Path(os.environ["WORK"],"rendered.yaml")
obj=yaml.safe_load(path.read_text(encoding="utf-8"))
svc=obj["services"]["bitmagnet-concept-explorer"]
assert svc["image"]==os.environ["CATALOG_SOURCE_IMAGE"],"source chart image changed"
svc["image"]=os.environ["IMAGE"]
path.write_text(yaml.safe_dump(obj,sort_keys=False),encoding="utf-8")
print("DISPOSABLE_IMAGE_BIND_ONLY; no catalog release or registry mutation")
PY
"$WORK/venv/bin/python" - <<'PY'
import os
from pathlib import Path
import yaml
compose = yaml.safe_load(Path(os.environ["WORK"], "rendered.yaml").read_text())
svc = compose["services"]["bitmagnet-concept-explorer"]
env = svc["environment"]
if isinstance(env, list):
    env = dict(item.split("=", 1) for item in env)
assert "BCE_AUTH_PASSWORD" not in env
assert env["BCE_AUTH_PASSWORD_FILE"] == "/run/secrets/bce-auth-password"
auth_mounts = [v for v in svc.get("volumes", []) if v.get("target") == env["BCE_AUTH_PASSWORD_FILE"]]
assert len(auth_mounts) == 1 and auth_mounts[0]["source"] == os.environ["AUTH_FILE"]
assert auth_mounts[0]["type"] == "bind" and auth_mounts[0]["read_only"] is True
assert auth_mounts[0].get("bind", {}).get("create_host_path") is False
assert env["BCE_CPE_GRAPH_FILE"] == "/opt/bce/research/graph-preview.json"
assert env["BCE_CPE_GRAPH_SHA256"] == os.environ["GRAPH_HASH"]
assert svc.get("read_only") is True and str(svc["user"]) in ("65532", "65532:65532")
mounts = [v for v in svc.get("volumes", []) if v.get("target") == env["BCE_CPE_GRAPH_FILE"]]
assert len(mounts) == 1 and mounts[0]["source"] == os.environ["GRAPH_FILE"]
assert mounts[0]["type"] == "bind" and mounts[0]["read_only"] is True
ports = svc.get("ports", [])
assert ports and all((p.get("host_ip") if isinstance(p, dict) else str(p).split(":")[0]) == "127.0.0.1" for p in ports)
print("RENDERED_GRAPH_MOUNT_PASS")
PY
# The preceding workflow step built and verified this exact source while the
# checkout was still clean, before the pinned upstream tree was materialized.
# Fail rather than rebuilding from a dirty tree or a floating builder.
if [[ "${BCE_AUTH_IMAGE_PREBUILT:-}" != "1" ]]; then
  echo "Source-pinned candidate image was not qualified before vendor checkout" >&2
  exit 1
fi
test "$(docker image inspect "$IMAGE" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$SOURCE_REVISION"
test "$(docker image inspect "$IMAGE" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = "$RELEASE_VERSION"
test "$(docker image inspect "$IMAGE" --format '{{index .Config.Labels "org.opencontainers.image.source"}}')" = "https://github.com/mark-e-deyoung/bitmagnet-concept-explorer"
test "$(docker image inspect "$IMAGE" --format '{{.Config.User}}')" = "65532:65532"
EXPECTED_IMAGE_ID="$(docker image inspect "$IMAGE" --format '{{.Id}}')"
test -n "$EXPECTED_IMAGE_ID"
docker compose -p "$PROJECT" -f "$COMPOSE" config >/dev/null
docker compose -p "$PROJECT" -f "$COMPOSE" up -d --pull never
CID="$(docker compose -p "$PROJECT" -f "$COMPOSE" ps -q bitmagnet-concept-explorer)"
test -n "$CID"
test "$(docker inspect "$CID" --format '{{.Image}}')" = "$EXPECTED_IMAGE_ID" || { echo "Realized container image differs from selected local candidate" >&2; exit 1; }
echo "RENDERED_CONTAINER_EXACT_LOCAL_IMAGE_BIND_PASS"
docker inspect "$CID" | "$WORK/venv/bin/python" -c '
import json, sys
c = json.load(sys.stdin)[0]
m = [v for v in c["Mounts"] if v["Destination"] == "/opt/bce/research/graph-preview.json"]
assert len(m) == 1 and m[0]["RW"] is False
auth = [v for v in c["Mounts"] if v["Destination"] == "/run/secrets/bce-auth-password"]
assert len(auth) == 1 and auth[0]["RW"] is False
assert not any(item.startswith("BCE_AUTH_PASSWORD=") for item in c["Config"]["Env"])
assert c["HostConfig"]["ReadonlyRootfs"] is True
print("RUNTIME_READONLY_GRAPH_MOUNT_PASS")
'
ready=0
for attempt in $(seq 1 30); do
  if curl --noproxy '*' -fsS --max-time 2 "$BASE_URL/healthz" >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
test "$ready" = 1 || { docker compose -p "$PROJECT" -f "$COMPOSE" logs --tail=80; exit 1; }
status="$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' "$BASE_URL/api/v1/concepts")"
test "$status" = 401 || { echo "Expected 401 for unauthenticated concept API, got $status" >&2; exit 1; }
status="$(curl --noproxy '*' -sS --max-time 5 -u 'fixture-user:wrong-password' -o /dev/null -w '%{http_code}' "$BASE_URL/api/v1/concepts")"
test "$status" = 401 || { echo "Expected 401 for incorrect file-backed password, got $status" >&2; exit 1; }
curl --noproxy '*' -fsS --max-time 10 -u 'fixture-user:fixture-password-not-for-deployment' \
  "$BASE_URL/api/v1/concepts" > "$WORK/concepts.json"
"$WORK/venv/bin/python" - <<'PY'
import json, os
from pathlib import Path
response = json.loads(Path(os.environ["WORK"], "concepts.json").read_text())
assert response.get("authority_status") == "pinned-preview-not-normative"
assert any(c.get("id") == "fixture.media" for c in response.get("concepts", []))
print("GRAPH_API_RUNTIME_PASS: synthetic graph loaded; authority provisional")
PY
# Restart only this disposable service. Re-observe the same local image and
# retained read-only generated inputs, rather than treating a healthy endpoint
# as proof of the artifact that was actually realized.
docker compose -p "$PROJECT" -f "$COMPOSE" restart bitmagnet-concept-explorer
RESTARTED_CID="$(docker compose -p "$PROJECT" -f "$COMPOSE" ps -q bitmagnet-concept-explorer)"
test "$RESTARTED_CID" = "$CID"
test "$(docker inspect "$RESTARTED_CID" --format '{{.Image}}')" = "$EXPECTED_IMAGE_ID"
test "$(sha256sum "$GRAPH_FILE" | cut -d' ' -f1)" = "$GRAPH_HASH"
test "$(git -C "$ROOT" hash-object "$ROOT/ix-dev/community/bitmagnet-concept-explorer/ix_values.yaml")" = "$CATALOG_BEFORE"
ready=0
for attempt in $(seq 1 30); do
  if curl --noproxy '*' -fsS --max-time 2 "$BASE_URL/healthz" >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
test "$ready" = 1 || { docker compose -p "$PROJECT" -f "$COMPOSE" logs --tail=80; exit 1; }
status="$(curl --noproxy '*' -sS --max-time 5 -o /dev/null -w '%{http_code}' "$BASE_URL/api/v1/concepts")"
test "$status" = 401
curl --noproxy '*' -fsS --max-time 10 -u 'fixture-user:fixture-password-not-for-deployment' "$BASE_URL/api/v1/concepts" > "$WORK/concepts-after-restart.json"
"$WORK/venv/bin/python" - <<'PY'
import json, os
from pathlib import Path
p = Path(os.environ["WORK"])
before = json.loads((p / "concepts.json").read_text())
after = json.loads((p / "concepts-after-restart.json").read_text())
assert after.get("authority_status") == before.get("authority_status") == "pinned-preview-not-normative"
assert after["concepts"] == before["concepts"], "generated graph changed across restart"
print("RESTART_EXACT_LOCAL_IMAGE_AND_RETAINED_GRAPH_AUTH_PASS; registry and native target HELD")
PY
docker compose -p "$PROJECT" -f "$COMPOSE" down -v --remove-orphans
test -z "$(docker ps -aq --filter name="$PROJECT")"
test -z "$(docker network ls -q --filter name="$PROJECT")"
echo "SYNTHETIC_GRAPH_MOUNT_F0_F3_PASS; native Foundry F4+, accepted CPE and hardware HELD"
