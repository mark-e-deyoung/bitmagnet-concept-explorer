import { test, expect } from '@playwright/test';

const TERM = 'Suche ภาษาไทย 動畫';

test('human-keyboard and automation input preserve one read-only query effect', async ({page}, info) => {
  const payloads = [];
  const externalRequests = [];
  page.on('request', req => {
    if (!req.url().startsWith('http://127.0.0.1:4175/')) {
      externalRequests.push(req.url());
    }
  });
  await page.route('**/api/v1/query/execute', async route => {
    payloads.push(route.request().postDataJSON());
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        state:'complete', read_only:true, results:[],
        track_counts:{direct:0,concept:0}, failures:[], warnings:[]
      })
    });
  });
  await page.goto('/', {waitUntil:'domcontentloaded'});
  const query = page.getByRole('textbox', {name:'Search phrase', exact:true});
  const submit = page.locator('#submit');

  // Native deterministic control
  await query.fill(TERM);
  await submit.click();
  await expect(page.locator('#status')).toContainText('Unique observed: 0');

  // Human-usable keyboard path, no generated typos or fabricated activity
  await query.fill('');
  await query.focus();
  await page.keyboard.insertText(TERM);
  await submit.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#status')).toContainText('Unique observed: 0');

  expect(payloads).toHaveLength(2);
  expect(payloads[0].query).toBe(TERM);
  expect(payloads[1].query).toBe(TERM);
  expect(payloads[0]).toEqual(payloads[1]);
  expect(payloads[0].include_web).toBe(false);
  expect(externalRequests).toEqual([]);
  await expect(query).toHaveValue(TERM);
  const browserEnv = await page.evaluate(() => ({
    locale: navigator.language,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    webdriverObserved: navigator.webdriver === true,
  }));
  expect(browserEnv.locale).toBe('th-TH');
  expect(browserEnv.timezone).toBe('Asia/Bangkok');
  console.log('BIF_CONSUMER_RECEIPT='+JSON.stringify({
    engine:info.project.name, semanticInputEqual:true, readOnly:true,
    externalRequests:externalRequests.length, browserEnv,
  }));
});

test('browser context termination prevents reusing a closed page', async ({browser}, info) => {
  const ctx = await browser.newContext({locale:'de-DE', timezoneId:'Europe/Berlin'});
  const page = await ctx.newPage();
  await page.goto('http://127.0.0.1:4175/', {waitUntil:'domcontentloaded'});
  const input = page.getByRole('textbox', {name:'Search phrase', exact:true});
  await input.fill('Masse Maße');
  await expect(input).toHaveValue('Masse Maße');
  await ctx.close();
  await expect(input.fill('should-not-run', {timeout:1000})).rejects.toThrow();
  console.log('BIF_CONSUMER_CLOSED_CONTEXT='+info.project.name);
});
