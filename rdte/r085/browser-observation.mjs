/** Paired ordinary/instrumented synthetic BCE browser observation.
 * Local fixture only, no live profiles, credentials, raw network or console
 * bodies, external sites, or general browser-control service.
 */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {performance} from 'node:perf_hooks';
import {chromium,firefox} from '@playwright/test';

const origin='http://127.0.0.1:4175';
const out='build/r085-browser-observation';
const engines={chromium,firefox};
const engine=process.argv[2];
assert(Object.hasOwn(engines,engine),'qualified engine required');
assert(process.env.GITHUB_ACTIONS==='true','public disposable runner only');
assert(process.env.GITHUB_REPOSITORY==='mark-e-deyoung/bitmagnet-concept-explorer');
const sha=raw=>createHash('sha256').update(raw).digest('hex');
const operation='prepare-synthetic-edition-search-without-submit';
const allowed=new Set(['/','/healthz','/favicon.ico','/robots.txt','/api/v1/capabilities',
 '/api/v1/concepts','/api/v1/sweeps/limits']);
const supported=new Set(['/api/v1/concepts','/api/v1/capabilities','/api/v1/sweeps/limits']);

async function boundedJSON(path){
 assert(supported.has(path));
 const r=await fetch(origin+path,{redirect:'error',signal:AbortSignal.timeout(5000)});
 assert.equal(r.status,200);
 const reader=r.body.getReader();
 const chunks=[];let total=0;
 try{
  for(;;){
   const {done,value}=await reader.read();
   if(done)break;
   total+=value.length;
   assert(total<=32768,'fixture response exceeds bound');
   chunks.push(Buffer.from(value));
  }
 }finally{await reader.cancel();}
 return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

const catalog=await boundedJSON('/api/v1/concepts');
assert.equal(catalog.snapshot_id,'public-ux-fixture-only');
assert.equal(catalog.authority_status,'pinned-preview-not-normative');
assert.deepEqual(catalog.concepts.map(x=>x.id),['public:creative','public:edition']);
const target=catalog.concepts[1];
const caps=await boundedJSON('/api/v1/capabilities');
assert.equal(caps.mutation,false);
assert.equal(caps.cpe_write,false);
const independent={snapshot_id:catalog.snapshot_id,concept_id:target.id,
 label:target.label,authority_status:catalog.authority_status,
 mutation:false,cpe_write:false};
const browser=await engines[engine].launch({headless:true});
await mkdir(out,{recursive:true});

async function sample(instrumented,negative=false){
 const context=await browser.newContext({viewport:{width:1440,height:900},serviceWorkers:'block',
   reducedMotion:'reduce'});
 const page=await context.newPage();
 let blocked=0,unexpected=0,submissions=0,errors=0,consoleErrors=0;
 const statuses=[];
 let overflow=false;
 const routeGuard=async route=>{
  const u=new URL(route.request().url());
  if(u.origin!==origin){blocked++;return route.abort();}
  if(route.request().method()!=='GET'||!allowed.has(u.pathname)){
   unexpected++;if(route.request().method()!=='GET')submissions++;
   return route.abort();
  }
  if(negative&&u.pathname==='/api/v1/concepts'){
   return route.fulfill({status:503,contentType:'application/json',
    body:JSON.stringify({error:'synthetic catalog unavailable'})});
  }
  return route.continue();
 };
 await context.route('**/*',routeGuard);
 // Both arms have the same containment guard. Only the instrumented arm
 // subscribes to response, console and page-error metadata. No bodies, text,
 // URL query strings, cookies, headers or authentication material retained.
 if(instrumented){
  page.on('pageerror',()=>{errors++;});
  page.on('console',m=>{if(m.type()==='error')consoleErrors++;});
  page.on('response',r=>{
   const u=new URL(r.url());
   if(u.origin===origin&&supported.has(u.pathname)){
    if(statuses.length>=64){overflow=true;return;}
    const t=r.request().timing();
    const elapsed=Number.isFinite(t.responseEnd)&&t.responseEnd>=0?
      Math.round(t.responseEnd*1000)/1000:null;
    statuses.push({route:u.pathname,status:r.status(),elapsed_ms:elapsed});
   }
  });
 }
 const started=performance.now();
 try{
  await page.goto(origin+'/#all-tools',{waitUntil:'domcontentloaded'});
  assert.equal(new URL(page.url()).origin,origin);
  let semantic;
  if(negative){
   await page.locator('#concept-filter-status').getByText('Concept finder unavailable.',{exact:true}).waitFor();
   assert.equal(await page.locator('#concept-list button').count(),0);
   assert.equal(await page.locator('#concept-prepare').isEnabled(),false);
   semantic={classification:'CATALOG_UNAVAILABLE',selected_concept:null,prepared_phrase:null};
  }else{
   const group=page.getByRole('group',{name:'Accessible concept selector'});
   await group.locator('button').last().waitFor();
   assert.equal(await group.locator('button').count(),2);
   const button=group.locator('button').last();
   await button.focus();
   await page.keyboard.press('Enter');
   // The app recreates the list on selection. Re-resolve the exact selected
   // element, rather than relying on a stale handle.
   await page.locator('#concept-list button[aria-pressed="true"]').waitFor();
   assert.equal(await page.locator('#concept-list button[aria-pressed="true"]').count(),1);
   const detail=await page.locator('#concept-detail').innerText();
   assert.equal(detail,'Selected: '+target.label);
   const selected=await page.locator('#concept-list button[aria-pressed="true"]').getAttribute('data-concept-id');
   assert.equal(selected,target.id);
   await page.getByRole('button',{name:'Prepare search from selected concept'}).click();
   const phrase=await page.getByRole('textbox',{name:'Search phrase',exact:true}).inputValue();
   assert.equal(phrase,target.label);
   assert.match(await page.locator('#graph-status').innerText(),/Preview only/);
   semantic={classification:'PREPARED_NOT_SUBMITTED',selected_concept:selected,
     prepared_phrase:phrase,selection_accessible:true,authority_status:independent.authority_status};
  }
  assert.equal(blocked,0,'unexpected external request');
  assert.equal(unexpected,0,'unexpected fixture method/path');
  assert.equal(submissions,0,'unexpected submission');
  assert.equal(overflow,false);
  const elapsed=Math.round((performance.now()-started)*1000)/1000;
  let visual=null;
  if(instrumented){
   // Capture only the public synthetic rendered page. The screenshot hash
   // is independent visual evidence, not proof of semantic equivalence.
   const screenshot=await page.screenshot({fullPage:false,animations:'disabled',
     timeout:5000});
   assert(screenshot.length<=2*1024*1024,'visual evidence exceeds bound');
   const name=engine+(negative?'-unavailable':'-instrumented')+'.png';
   await writeFile(out+'/'+name,screenshot);
   visual={name,sha256:sha(screenshot),bytes:screenshot.length};
   assert.equal(errors,0,'unexpected page errors');
   assert(statuses.some(r=>r.route==='/api/v1/concepts'&&r.status===(negative?503:200)),
     'catalog response not independently observed');
  }
  return {semantic,elapsed_ms:elapsed,visual,
   response_observations:instrumented?statuses:null,
   page_error_count:instrumented?errors:null,
   console_error_count:instrumented?consoleErrors:null,
   external_requests_blocked:blocked,unexpected_requests_blocked:unexpected,
   submissions_observed:submissions};
 }finally{await context.close();}
}

try{
 const ordinary=await sample(false);
 const instrumented=await sample(true);
 assert.deepEqual(ordinary.semantic,instrumented.semantic,'instrumentation changed semantic result');
 const unavailable=await sample(true,true);
 assert.equal(unavailable.semantic.classification,'CATALOG_UNAVAILABLE');
 assert.notEqual(unavailable.semantic.classification,instrumented.semantic.classification);
 const receipt={schema:'bce-synthetic-browser-observation/v1',
   classification:'REAL_BROWSER_SYNTHETIC_FIXTURE_ONLY',
   operation,engine,browser_version:browser.version(),
   source_sha:process.env.GITHUB_SHA,independent_fixture_api:independent,
   ordinary,instrumented,unavailable,
   same_semantic_outcome:true,observer_elapsed_difference_ms:
    Math.round((instrumented.elapsed_ms-ordinary.elapsed_ms)*1000)/1000,
   perturbation_statistically_characterized:false,
   source_api_is_synthetic:true,live_profile_used:false,raw_network_retained:false,
   native_F2_F6:'NOT_RUN',mutation_authorized:false,release_admitted:false};
 await writeFile(out+'/'+engine+'-receipt.json',JSON.stringify(receipt,null,2)+'\n');
 console.log('BCE_BROWSER_OBSERVATION_MATCH',JSON.stringify({
  engine,ordinary_ms:ordinary.elapsed_ms,instrumented_ms:instrumented.elapsed_ms,
  difference_ms:receipt.observer_elapsed_difference_ms,unavailable:unavailable.semantic.classification,
  same_semantic_outcome:true,raw_network_retained:false,native_F2_F6:'NOT_RUN'}));
}finally{await browser.close();}
