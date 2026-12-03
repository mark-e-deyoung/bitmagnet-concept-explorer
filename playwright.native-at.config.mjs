import { defineConfig } from '@playwright/test';
// Pinned integration predates withGuidepup; explicitly set headed single-worker config.
export default defineConfig({
 testDir:'./tests/at',
 testMatch: process.platform==='win32'?'**/nvda.spec.mjs':'**/voiceover.spec.mjs',
 timeout:240000,retries:0,workers:1,fullyParallel:false,
 reporter:[['list'],['json',{outputFile:'build/native-at/results.json'}]],
 outputDir:'build/native-at/traces',
 use:{browserName:process.platform==='win32'?'chromium':'webkit',headless:false,
  baseURL:'http://127.0.0.1:4175',trace:'retain-on-failure',screenshot:'only-on-failure'},
 webServer:{command:'node scripts/ux/fixture-server.mjs',url:'http://127.0.0.1:4175/healthz',reuseExistingServer:false,timeout:30000}
});
