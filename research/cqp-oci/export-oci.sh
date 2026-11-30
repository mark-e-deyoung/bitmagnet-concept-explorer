#!/usr/bin/env bash
# Source-only, no-egress OCI artifact export for a local CQP/TrueNAS candidate.
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
: "${RUNNER_TEMP:=/tmp}"
SOURCE="$(git rev-parse HEAD)"
TREE="$(git rev-parse HEAD^{tree})"
VERSION="$(cat VERSION)"
CONTAINERFILE_BLOB="$(git hash-object Containerfile)"
IMAGE="cqp-local-bce:src-${SOURCE:0:12}"
OUT="$RUNNER_TEMP/cqp-candidate-oci"
TMP="$RUNNER_TEMP/cqp-candidate-source"
mkdir -p "$OUT" "$TMP"
cleanup() {
  code="$?"; trap - EXIT; set +e
  if [ "$code" -ne 0 ]; then
    echo 'CQP OCI candidate qualification FAILED, no image admitted' >&2
    docker logs cqp-candidate-healthcheck --tail 80 >&2 || true
  fi
  docker rm -f cqp-candidate-healthcheck >/dev/null 2>&1 || true
  rm -rf "$TMP"
  exit "$code"
}
trap cleanup EXIT

# The build context contains only the immutable repository tree, excluding
# ignored/untracked local data and local private CPE credentials.
mkdir -p "$TMP/src"
git archive --format=tar "$SOURCE" | tar -xf - -C "$TMP/src"
test "$(git hash-object "$TMP/src/Containerfile")" = "$CONTAINERFILE_BLOB"
echo "CQP_OCI_SOURCE=$SOURCE TREE=$TREE CONTAINERFILE_BLOB=$CONTAINERFILE_BLOB"
docker build --file "$TMP/src/Containerfile" --build-arg RELEASE_VERSION="$VERSION" --build-arg SOURCE_REVISION="$SOURCE" -t "$IMAGE" "$TMP/src"
docker image inspect "$IMAGE" >"$OUT/image-inspect.json"
USER="$(docker image inspect "$IMAGE" --format '{{.Config.User}}')"
ENTRY="$(docker image inspect "$IMAGE" --format '{{json .Config.Entrypoint}}')"
LABEL="$(docker image inspect "$IMAGE" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')"
VERSION_LABEL="$(docker image inspect "$IMAGE" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')"
ID="$(docker image inspect "$IMAGE" --format '{{.Id}}')"
if [ "$USER" != '65532:65532' ] || [ "$ENTRY" != '["/bce"]' ] || [ "$LABEL" != "$SOURCE" || "$VERSION_LABEL" != "$VERSION" ]; then
  echo 'Candidate OCI source/user/entrypoint identity mismatch' >&2
  exit 1
fi

# A strict no-network execution tests BCE's own built-in healthcheck; it does
# not contact Bitmagnet, SearXNG, a browser, tracker, DHT or a model.
docker run -d --name cqp-candidate-healthcheck --network none --read-only \
  --cap-drop ALL --security-opt no-new-privileges \
  -e BCE_LISTEN=127.0.0.1:3086 "$IMAGE" >/dev/null
healthy=0
for _ in $(seq 1 40); do
  state="$(docker inspect cqp-candidate-healthcheck --format '{{.State.Health.Status}}' 2>/dev/null || true)"
  if [ "$state" = healthy ]; then healthy=1; break; fi
  if [ "$state" = unhealthy ]; then break; fi
  sleep 1
done
if [ "$healthy" != 1 ]; then
  echo 'Candidate no-network Docker healthcheck failed' >&2
  exit 1
fi
printf 'PASS: actual source-built BCE OCI with zero network and read-only rootfs\n'

docker save -o "$OUT/bce-cqp-candidate-image.tar" "$IMAGE"
sha256sum "$OUT/bce-cqp-candidate-image.tar" >"$OUT/SHA256SUMS"
SOURCE_SHA="$SOURCE" SOURCE_TREE="$TREE" RELEASE_VERSION="$VERSION" SOURCE_CONTAINERFILE="$CONTAINERFILE_BLOB" \
IMAGE_NAME="$IMAGE" IMAGE_ID="$ID" IMAGE_USER="$USER" IMAGE_ENTRY="$ENTRY" \
python3 - "$OUT" <<'PY'
import hashlib, json, os, pathlib, sys
out=pathlib.Path(sys.argv[1]); tar=out/'bce-cqp-candidate-image.tar'
manifest={
 'schema':'cqp-oci-candidate-v1',
 'stage':'research-only-not-released-not-admitted',
 'source_sha':os.environ['SOURCE_SHA'],
 'source_tree':os.environ['SOURCE_TREE'],
 'version':os.environ['RELEASE_VERSION'],
 'containerfile_blob':os.environ['SOURCE_CONTAINERFILE'],
 'image_name':os.environ['IMAGE_NAME'],
 'image_config_id':os.environ['IMAGE_ID'],
 'user':os.environ['IMAGE_USER'],
 'entrypoint':json.loads(os.environ['IMAGE_ENTRY']),
 'network':'none',
 'read_only_rootfs':True,
 'no_live_provider_requests':True,
 'health':'healthy',
 'archive_sha256':hashlib.file_digest(tar.open('rb'),'sha256').hexdigest(),
 'archive_bytes':tar.stat().st_size,
 'retention_days':14,
 'release_admitted':False,
 'cpe_semantic_authority':False,
}
(out/'candidate-manifest.json').write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n')
print('CQP_OCI_CANDIDATE_SOURCE='+manifest['source_sha'])
print('CQP_OCI_CANDIDATE_IMAGE='+manifest['image_config_id'])
print('CQP_OCI_CANDIDATE_SHA256='+manifest['archive_sha256'])
print('CQP_OCI_CANDIDATE_PASS=1 LOCAL_TRUE_NAS_APPLY=0 PUBLIC_GHCR_PUSH=0')
PY
