#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
APP_ROOT="$PWD/ix-dev/community/bitmagnet-concept-explorer"
WORK="${RUNNER_TEMP:-/tmp}/cqp-truechart-rdte"
APPS="$PWD/truenas-apps"
mkdir -p "$WORK"
# Workflow checks out immutable upstream source separately at this location.
test -f "$APPS/.github/scripts/ci.py"
rm -rf "$APPS/ix-dev/community/bitmagnet-concept-explorer"
cp -a "$APP_ROOT" "$APPS/ix-dev/community/"
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/pip" -q install --disable-pip-version-check pyyaml
PY="$WORK/venv/bin/python"

render() {
  (cd "$APPS" && "$PY" .github/scripts/ci.py --app bitmagnet-concept-explorer --train community \
    --test-file "$1" --render-only=True --skip-metadata)
}
for case in 'basic-values.yaml:disabled' 'private-enabled-values.yaml:enabled'; do
  name="${case%%:*}"; mode="${case##*:}"
  echo "CQP_NATIVE_RENDER=$name EXPECT=$mode"
  render "$name"
  cp "$APPS/ix-dev/community/bitmagnet-concept-explorer/templates/rendered/docker-compose.yaml" "$WORK/cqp-${mode}.yaml"
  "$PY" research/cqp-truechart/verify_compose.py "$mode" "$WORK/cqp-${mode}.yaml"
done
for case in 'bad-cqp-published-values.yaml:container-only' 'bad-cqp-no-url-values.yaml:private HTTPS' 'bad-cqp-no-backend-values.yaml:GraphQL'; do
  name="${case%%:*}"; reason="${case#*:}"
  echo "CQP_NATIVE_NEGATIVE_RENDER=$name"
  if render "$name" >"$WORK/cqp-negative.log" 2>&1; then
    echo 'Invalid CQP values unexpectedly rendered' >&2
    exit 1
  fi
  if ! grep -qF "$reason" "$WORK/cqp-negative.log"; then
    echo "Invalid render failed for an unrelated reason; expected: $reason" >&2
    tail -n 30 "$WORK/cqp-negative.log" >&2
    exit 1
  fi
  echo "PASS: $name rejected with its expected specific source guard"
done
printf 'CQP_TRUENAS_NATIVE_RENDER_PASS=1 NEGATIVE_RENDER_GATES=3 HOST_APPLY=0\n'
