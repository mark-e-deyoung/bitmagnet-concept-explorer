import assert from 'node:assert/strict';
import {spawn, execFile} from 'node:child_process';
import {createServer} from 'node:http';
import {once} from 'node:events';
import {promisify} from 'node:util';
import {chromium, expect} from '@playwright/test';

const [service, cli] = process.argv.slice(2);
const username = 'r03-fixture';
const password = 'fictional-fixture-password';
const auth = {BCE_AUTH_USER: username, BCE_AUTH_PASSWORD: password};
const headers = {authorization: 'Basic ' + Buffer.from(username + ':' + password).toString('base64')};
const calls = [];
const unexpected = [];
const empty = 'fictional-empty';
const failed = 'fictional-failed';

async function listen(server) {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  return server.address().port;
}

const fixture = createServer(async (request, response) => {
  try {
    let body = '';
    for await (const chunk of request) body += chunk;
    const operation = JSON.parse(body);
    const phrase = operation.variables.input.queryString;
    if (request.method !== 'POST' || request.url !== '/graphql' ||
        !operation.query.startsWith('query Search') || ![empty, failed].includes(phrase)) {
      unexpected.push('unexpected upstream operation');
      response.writeHead(400).end();
      return;
    }
    calls.push(phrase);
    const result = {data: {torrentContent: {search: {items: [], hasNextPage: false}}}};
    if (phrase === failed) result.errors = [{message: 'fictional upstream failure'}];
    response.writeHead(200, {'Content-Type': 'application/json'}).end(JSON.stringify(result));
  } catch (error) {
    unexpected.push(String(error));
    response.writeHead(400).end();
  }
});

const fixturePort = await listen(fixture);
const reservation = createServer();
const port = await listen(reservation);
await new Promise((resolve, reject) => reservation.close(error => error ? reject(error) : resolve()));
const origin = 'http://127.0.0.1:' + port;
let server;
let browser;
try {
  server = spawn(service, [], {env: {...auth, BCE_LISTEN: '127.0.0.1:' + port,
    BCE_BITMAGNET_GRAPHQL: 'http://127.0.0.1:' + fixturePort + '/graphql'}, stdio: 'inherit'});
  let online = false;
  for (let i = 0; i < 60; i++) {
    const response = await fetch(origin + '/healthz').catch(() => null);
    if (response?.ok) { await response.text(); online = true; break; }
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  assert(online, 'BCE did not become ready');
  const caps = await fetch(origin + '/api/v1/capabilities', {headers}).then(r => r.json());
  assert.equal(caps.execute, true);
  assert.equal(caps.mutation, false);
  assert.equal((await fetch(origin + '/api/v1/capabilities')).status, 401);
  browser = await chromium.launch();
  const page = await browser.newPage({httpCredentials: {username, password}});
  await page.goto(origin);
  await expect(page.locator('#submit')).toHaveText('Run read-only search');
  const runCLI = promisify(execFile);
  for (const [phrase, state] of [[empty, 'complete'], [failed, 'failed']]) {
    await page.locator('#query').fill(phrase);
    const pending = page.waitForResponse(r => r.url() === origin + '/api/v1/query/execute');
    await page.locator('#submit').press('Enter');
    const browserResponse = await pending;
    assert.equal(browserResponse.status(), 200);
    const browserRecord = await browserResponse.json();
    await expect(page.locator('#status')).toContainText('State: ' + state);
    const httpResponse = await fetch(origin + '/api/v1/query/execute', {
      method: 'POST', headers: {...headers, 'content-type': 'application/json'},
      body: JSON.stringify(browserResponse.request().postDataJSON()),
    });
    assert.equal(httpResponse.status, 200);
    const httpRecord = await httpResponse.json();
    const cliResult = await runCLI(cli, ['-server', origin, '-operation', 'execute', '-query', phrase],
      {env: auth, timeout: 5000});
    const cliRecord = JSON.parse(cliResult.stdout);
    const projection = ({state, results, failures, coverage}) => ({state, results, failures, coverage});
    assert.deepEqual(projection(browserRecord), projection(httpRecord));
    assert.deepEqual(projection(cliRecord), projection(httpRecord));
    assert.equal(httpRecord.state, state);
    assert.deepEqual(httpRecord.results, []);
    assert.equal(Boolean(httpRecord.failures.length), state === 'failed');
    console.log(JSON.stringify({phrase, state, browser: true, http: true, cli: true}));
  }
  assert.deepEqual(unexpected, []);
  assert.deepEqual(calls, [empty, empty, empty, failed, failed, failed]);
  console.log('PASS same-process real BCE browser, HTTP and CLI with six synthetic read-only queries');
} finally {
  await browser?.close();
  server?.kill();
  fixture.close();
}
