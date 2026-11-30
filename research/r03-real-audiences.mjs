import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {chromium, expect} from '@playwright/test';

const origin = 'http://127.0.0.1:3086';
const username = 'fixture-user';
const password = 'fixture-password-long-2026';
const basic = 'Basic ' + Buffer.from(username + ':' + password).toString('base64');
const headers = {authorization: basic, 'content-type': 'application/json'};
const caps = await fetch(origin + '/api/v1/capabilities', {headers});
assert.equal(caps.status, 200);
const capabilities = await caps.json();
assert.equal(capabilities.execute, true);
assert.equal(capabilities.mutation, false);
const projection = ({state, results, failures, coverage}) => ({
  state, ids: results.map(row => row.info_hash).sort(), failures, coverage,
});
const cli = promisify(execFile);
const browser = await chromium.launch();
try {
  const page = await browser.newPage({httpCredentials: {username, password}});
  await page.route('**/*', route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    return route.abort();
  });
  await page.goto(origin);
  await expect(page.locator('#submit')).toHaveText('Run read-only search');
  for (const [phrase, count] of [['Barsoom', 2], ['BCE fictional unmatched control 9999', 0]]) {
    await page.locator('#query').fill(phrase);
    const pending = page.waitForResponse(r => r.url() === origin + '/api/v1/query/execute');
    await page.locator('#submit').press('Enter');
    const fromBrowser = await pending;
    assert.equal(fromBrowser.status(), 200);
    const browserBody = await fromBrowser.json();
    await expect(page.locator('#status')).toContainText('State: complete · Unique observed: ' + count);
    const fromHTTP = await fetch(origin + '/api/v1/query/execute', {
      method: 'POST', headers, body: JSON.stringify(fromBrowser.request().postDataJSON()),
    });
    assert.equal(fromHTTP.status, 200);
    const httpBody = await fromHTTP.json();
    const {stdout} = await cli(process.argv[2], ['-server', origin, '-operation', 'execute', '-query', phrase],
      {env: {BCE_AUTH_USER: username, BCE_AUTH_PASSWORD: password}, timeout: 10000});
    const cliBody = JSON.parse(stdout);
    const observed = projection(httpBody);
    assert.equal(observed.state, 'complete');
    assert.equal(observed.ids.length, count);
    assert(observed.ids.every(id => typeof id === 'string' && id.length > 0));
    assert.equal(new Set(observed.ids).size, count);
    assert.deepEqual(observed.failures, []);
    assert.deepEqual(projection(browserBody), observed);
    assert.deepEqual(projection(cliBody), observed);
    console.log(JSON.stringify({check: count ? 'nonempty' : 'true_empty', state: observed.state,
      unique: count, browser: true, http: true, cli: true}));
  }
  console.log('PASS same-process browser, HTTP and CLI against actual pinned Bitmagnet');
} finally {
  await browser.close();
}
