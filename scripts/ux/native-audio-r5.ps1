$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force build/native-at | Out-Null
Remove-Item build/native-at/stop-capture,build/native-at/capture-ready -ErrorAction SilentlyContinue
$p = Start-Process -FilePath python -ArgumentList '-u','scripts/ux/capture-native-audio-r5.py' -PassThru -RedirectStandardOutput build/native-at/loopback-stdout.log -RedirectStandardError build/native-at/loopback-stderr.log
$nativeExit = 1
try {
  for ($i=0; $i -lt 20; $i++) {
    if ((Test-Path build/native-at/capture-ready) -or $p.HasExited) { break }
    Start-Sleep -Milliseconds 500
    $p.Refresh()
  }
  # The real AT speech test still runs if the hosted render endpoint is unavailable.
  npx playwright test --config playwright.native-at.config.mjs
  $nativeExit = $LASTEXITCODE
} finally {
  New-Item -ItemType File -Force build/native-at/stop-capture | Out-Null
  if (-not $p.WaitForExit(15000)) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
}
$acousticExit = 1
if (Test-Path build/native-at/loopback.json) {
  $receipt = Get-Content build/native-at/loopback.json -Raw | ConvertFrom-Json
  if ($receipt.status -eq 'CAPTURED_SIGNAL' -and (Test-Path build/native-at/native-output.wav)) { $acousticExit = 0 }
}
@{nativeSpeechExit=$nativeExit;acousticSignalExit=$acousticExit;source=$env:GITHUB_SHA} | ConvertTo-Json | Set-Content build/native-at/gates.json
if ($nativeExit -ne 0 -or $acousticExit -ne 0) { exit 1 }
