import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./tests/ux-r4',workers:1,retries:0,use:{browserName:'chromium',baseURL:'http://127.0.0.1:4175',trace:'retain-on-failure'},webServer:{command:'node scripts/ux/fixture-server.mjs',url:'http://127.0.0.1:4175/healthz',reuseExistingServer:false,timeout:15000}});
