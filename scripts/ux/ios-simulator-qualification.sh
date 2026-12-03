#!/usr/bin/env bash
set -euo pipefail

mkdir -p build/ios-simulator

echo "==> Inspecting available iOS simulators"
xcrun simctl list devices available | grep -E "iPhone|iPad" || true

# Find the first available iPhone simulator UUID
DEVICE_UUID=$(xcrun simctl list devices available | grep -E "iPhone" | head -n1 | sed -E 's/.*\(([A-F0-9-]+)\).*/\1/' || true)

if [ -z "$DEVICE_UUID" ]; then
  echo "==> No pre-created iPhone simulator found; querying available runtimes..."
  RUNTIME=$(xcrun simctl list runtimes | grep -E "iOS" | tail -n1 | awk '{print $NF}' || true)
  DEVICE_TYPE="com.apple.CoreSimulator.SimDeviceType.iPhone-15"
  echo "==> Creating iOS Simulator: iPhone 15 with runtime $RUNTIME"
  DEVICE_UUID=$(xcrun simctl create "BCE-Qualification-iPhone" "$DEVICE_TYPE" "$RUNTIME")
fi

echo "==> Selected iOS Simulator Device UUID: $DEVICE_UUID"

# Boot the simulator in headless mode
echo "==> Booting iOS simulator in headless mode..."
xcrun simctl boot "$DEVICE_UUID"

# Ensure cleanup on exit
cleanup() {
  echo "==> Cleaning up background services and simulator..."
  if [ -n "${SERVER_PID:-}" ]; then
    kill "$SERVER_PID" 2>/dev/null || true
  fi
  xcrun simctl shutdown "$DEVICE_UUID" 2>/dev/null || true
}
trap cleanup EXIT

# Wait for simulator to finish booting
xcrun simctl bootstatus "$DEVICE_UUID" -b

echo "==> Simulator booted successfully"

# Start the UX fixture server
echo "==> Starting local UX fixture server on port 4175..."
BCE_IOS_WITNESS=1 UX_FIXTURE_PORT=4175 node scripts/ux/fixture-server.mjs > build/ios-simulator/fixture-server.log 2>&1 &
SERVER_PID=$!

# Wait for fixture server health check
echo "==> Awaiting fixture server health check..."
HEALTHY=0
for i in $(seq 1 40); do
  if curl --noproxy '*' -fsS http://127.0.0.1:4175/healthz >/dev/null 2>&1; then
    HEALTHY=1
    echo "==> Fixture server is healthy on 127.0.0.1:4175 (attempt $i)"
    break
  fi
  sleep 1
done

if [ "$HEALTHY" -ne 1 ]; then
  echo "==> ERROR: Fixture server failed to start within timeout"
  cat build/ios-simulator/fixture-server.log || true
  exit 1
fi

# Retain a diagnostic on both attempts. A screenshot alone can depict a
# home screen or browser error; require actual Safari route witnesses.
OUT=build/ios-simulator
LOG="$OUT/fixture-server.log"
URL="http://127.0.0.1:4175/"
OPEN_OK=0
WITNESS_OK=0
# Explicitly launch the native browser before dispatch. Not a real AT test.
xcrun simctl launch "$DEVICE_UUID" com.apple.mobilesafari >"$OUT/safari-launch.log" 2>&1 || true
for attempt in 1 2; do
  echo "==> Mobile Safari attempt $attempt (maximum two)"
  if xcrun simctl openurl "$DEVICE_UUID" "$URL" >"$OUT/openurl-$attempt.log" 2>&1; then
    OPEN_OK=1
  else
    cat "$OUT/openurl-$attempt.log"
  fi
  for i in $(seq 1 15); do
    if grep -Fq 'BCE_IOS_WITNESS / 200' "$LOG" &&
       grep -Fq 'BCE_IOS_WITNESS /api/v1/capabilities 200' "$LOG" &&
       grep -Fq 'BCE_IOS_WITNESS /api/v1/concepts 200' "$LOG"; then
      WITNESS_OK=1
      break
    fi
    sleep 1
  done
  xcrun simctl io "$DEVICE_UUID" screenshot "$OUT/attempt-$attempt.png" || true
  if [ "$OPEN_OK" -eq 1 ] && [ "$WITNESS_OK" -eq 1 ]; then break; fi
done
# Read back only isolated synthetic navigation evidence.
grep -F 'BCE_IOS_WITNESS ' "$LOG" >"$OUT/route-witnesses.txt" || true
xcrun simctl spawn "$DEVICE_UUID" log show --last 90s --style compact --predicate 'process == "MobileSafari"' >"$OUT/safari-diagnostics.log" 2>&1 || true
SCREENSHOT_PATH="$OUT/ios-safari-concept-explorer.png"
xcrun simctl io "$DEVICE_UUID" screenshot "$SCREENSHOT_PATH" || true
SIZE=0
if [ -s "$SCREENSHOT_PATH" ]; then SIZE=$(wc -c <"$SCREENSHOT_PATH" | tr -d ' '); fi
STATE=FAILED_NAVIGATION_WITNESS
if [ "$OPEN_OK" -eq 1 ] && [ "$WITNESS_OK" -eq 1 ] && [ "$SIZE" -gt 0 ]; then
  STATE=PASS_SYNTHETIC_NAVIGATION_ONLY
fi
cat >"$OUT/receipt.json" <<EOF
{
  "device_uuid": "$DEVICE_UUID",
  "platform": "iOS Simulator",
  "browser": "Mobile Safari / WebKit",
  "source": "${GITHUB_SHA:-local-unpinned}",
  "url": "$URL",
  "openurl_ok": $OPEN_OK,
  "fixture_route_witnesses_ok": $WITNESS_OK,
  "screenshot_bytes": $SIZE,
  "status": "$STATE",
  "assistive_technology_qualified": false,
  "physical_device_qualified": false
}
EOF
cat "$OUT/receipt.json"
[ "$STATE" = PASS_SYNTHETIC_NAVIGATION_ONLY ]
