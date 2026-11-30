import { defineConfig } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');

export default defineConfig({
  testDir: '.',
  testMatch: '**/bif-consumer.spec.mjs',
  fullyParallel: false,
  retries: 0,
  workers: 1,
  timeout: 25000,
  expect: { timeout: 8000 },
  reporter: [['list'], ['html', {outputFolder:'build/bif-consumer-report', open:'never'}]],
  outputDir: 'build/bif-consumer-results',
  webServer: {
    command: 'node scripts/ux/fixture-server.mjs',
    cwd: root,
    url: 'http://127.0.0.1:4175/healthz',
    reuseExistingServer: false,
    timeout: 12000,
  },
  use: {
    baseURL: 'http://127.0.0.1:4175',
    locale: 'th-TH',
    timezoneId: 'Asia/Bangkok',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {name:'chromium', use:{browserName:'chromium'}},
    {name:'firefox', use:{browserName:'firefox'}},
    {name:'webkit', use:{browserName:'webkit'}},
  ],
});
