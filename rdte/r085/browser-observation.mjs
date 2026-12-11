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
const out='build/r086-browser-observation';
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

const ms=value=>Math.round(value*1000)/1000;

async function semanticSnapshot(page,negative){
 if(negative){
  assert.equal(await page.locator('#concept-filter-status').innerText(),'Concept finder unavailable.');
  assert.equal(await page.locator('#concept-list button').count(),0);
  assert.equal(await page.locator('#concept-prepare').isEnabled(),false);
  return {classification:'CATALOG_UNAVAILABLE',selected_concept:null,prepared_phrase:null};
 }
 const group=page.getByRole('group',{name:'Accessible concept selector'});
 assert.equal(await group.locator('button').count(),2);
 const selected=page.locator('#concept-list button[aria-pressed="true"]');
 assert.equal(await selected.count(),1);
 assert.equal(await page.locator('#concept-detail').innerText(),'Selected: '+target.label);
 const id=await selected.getAttribute('data-concept-id');
 assert.equal(id,target.id);
 const phrase=await page.getByRole('textbox',{name:'Search phrase',exact:true}).inputValue();
 assert.equal(phrase,target.label);
 assert.match(await page.locator('#graph-status').innerText(),/Preview only/);
 return {classification:'PREPARED_NOT_SUBMITTED',selected_concept:id,prepared_phrase:phrase,
         selection_accessible:true,authority_status:independent.authority_status};
}

async function visualCapture(page,name,animations){
 assert(['allow','disabled'].includes(animations));
 const options={fullPage:false,animations,timeout:5000};
 const started=performance.now();
 const screenshot=await page.screenshot(options);
 const elapsed_ms=ms(performance.now()-started);
 assert(screenshot.length<=2*1024*1024,'visual evidence exceeds bound');
 await writeFile(out+'/'+name,screenshot);
 return {name,sha256:sha(screenshot),bytes:screenshot.length,
         options,capture_elapsed_ms:elapsed_ms};
}

async function sample(instrumented,negative=false,arm='control'){
 const context=await browser.newContext({viewport:{width:1440,height:900},serviceWorkers:'block',
   reducedMotion:'reduce'});
 const page=await context.newPage();
 let blocked=0,unexpected=0,submissions=0,errors=0,consoleErrors=0;
 const statuses=[];
 const requestRows=new Map();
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
    const request=r.request();
    const row={route:u.pathname,status:r.status(),elapsed_ms:null,
       timing_state:'UNKNOWN_NOT_FINISHED'};
    statuses.push(row);
    requestRows.set(request,row);
   }
  });
  page.on('requestfinished',request=>{
   const row=requestRows.get(request);
   if(!row)return;
   const t=request.timing();
   const known=Number.isFinite(t.responseEnd)&&t.responseEnd>=0;
   row.elapsed_ms=known?ms(t.responseEnd):null;
   row.timing_state=known?'REQUEST_FINISHED_TIMING':'FINISHED_TIMING_UNAVAILABLE';
   requestRows.delete(request);
  });
 }
 const started=performance.now();
 try{
  await page.goto(origin+'/#all-tools',{waitUntil:'domcontentloaded'});
  assert.equal(new URL(page.url()).origin,origin);
  if(negative){
   await page.locator('#concept-filter-status').getByText('Concept finder unavailable.',{exact:true}).waitFor();
  }else{
   const group=page.getByRole('group',{name:'Accessible concept selector'});
   await group.locator('button').last().waitFor();
   assert.equal(await group.locator('button').count(),2);
   await group.locator('button').last().focus();
   await page.keyboard.press('Enter');
   await page.getByRole('button',{name:'Prepare search from selected concept'}).click();
  }
  const semantic_before=await semanticSnapshot(page,negative);
  const operation_elapsed_ms=ms(performance.now()-started);
  // Ordinary arm has no screenshot; both arms independently reobserve state.
  // Animation-allowed capture is the baseline. Disabled is tested separately.
  const visual=instrumented?await visualCapture(page,engine+'-'+arm+'.png','allow'):null;
  const postStarted=performance.now();
  const semantic_after=await semanticSnapshot(page,negative);
  const post_observation_elapsed_ms=ms(performance.now()-postStarted);
  assert.deepEqual(semantic_before,semantic_after,'capture or observation changed semantic state');
  assert.equal(blocked,0,'unexpected external request');
  assert.equal(unexpected,0,'unexpected fixture method/path');
  assert.equal(submissions,0,'unexpected submission');
  assert.equal(overflow,false);
  if(instrumented){
   assert.equal(errors,0,'unexpected page errors');
   assert(statuses.some(r=>r.route==='/api/v1/concepts'&&r.status===(negative?503:200)),
     'catalog response not independently observed');
  }
  return {semantic:semantic_before,semantic_after,pre_post_equal:true,
   operation_elapsed_ms,visual,post_observation_elapsed_ms,
   inclusive_elapsed_ms:ms(performance.now()-started),
   response_observations:instrumented?statuses.map(r=>({...r})):null,
   page_error_count:instrumented?errors:null,
   console_error_count:instrumented?consoleErrors:null,
   external_requests_blocked:blocked,unexpected_requests_blocked:unexpected,
   submissions_observed:submissions};
 }finally{await context.close();}
}

async function captureEffectControl(){
 // Dedicated in-memory public fixture, not the BCE application. A long finite
 // CSS transition changes the visible state only on transition completion.
 // Capturing with animations disabled can fast-forward that transition.
 const context=await browser.newContext({viewport:{width:640,height:360},
   serviceWorkers:'block',reducedMotion:'no-preference'});
 await context.route('**/*',route=>route.abort());
 const page=await context.newPage();
 try{
  await page.setContent('<style>#box{opacity:.2;transition:opacity 30s linear;width:80px;height:80px;background:navy}</style><div id="box" data-state="pending">Synthetic capture control</div>');
  await page.evaluate(()=>{
   const box=document.querySelector('#box');
   box.addEventListener('transitionend',()=>{box.dataset.state='complete';});
   getComputedStyle(box).opacity;
   box.style.opacity='1';
  });
  await page.waitForFunction(()=>document.querySelector('#box').getAnimations()
    .some(a=>a.playState==='running'),null,{timeout:3000});
  const state=()=>page.locator('#box').getAttribute('data-state');
  const before=await state();
  assert.equal(before,'pending');
  const allowed=await visualCapture(page,engine+'-capture-allowed.png','allow');
  const afterAllowed=await state();
  assert.equal(afterAllowed,before,'animation-allowed capture altered fixture state');
  const disabled=await visualCapture(page,engine+'-capture-disabled.png','disabled');
  await page.waitForFunction(()=>document.querySelector('#box').dataset.state==='complete',
     null,{timeout:3000});
  const afterDisabled=await state();
  assert.notEqual(afterDisabled,afterAllowed);
  assert.throws(()=>assert.deepEqual(afterAllowed,afterDisabled),assert.AssertionError);
  return {classification:'SYNTHETIC_CAPTURE_EFFECT_DETECTED',before,
    after_allowed:afterAllowed,after_disabled:afterDisabled,allowed,disabled,
    semantic_change_refused:true,not_bce_regression:true};
 }finally{await context.close();}
}

try{
 const pairs=[];
 for(const [index,order] of [['ordinary','instrumented'],['instrumented','ordinary']].entries()){
  const arms={};
  for(const name of order)arms[name]=await sample(name==='instrumented',false,'pair-'+(index+1)+'-'+name);
  assert.deepEqual(arms.ordinary.semantic,arms.instrumented.semantic);
  assert.deepEqual(arms.ordinary.semantic_after,arms.instrumented.semantic_after);
  pairs.push({pair:index+1,order,ordinary:arms.ordinary,instrumented:arms.instrumented,
    operation_difference_ms:ms(arms.instrumented.operation_elapsed_ms-arms.ordinary.operation_elapsed_ms),
    inclusive_difference_ms:ms(arms.instrumented.inclusive_elapsed_ms-arms.ordinary.inclusive_elapsed_ms)});
 }
 const unavailable=await sample(true,true,'unavailable');
 assert.equal(unavailable.semantic.classification,'CATALOG_UNAVAILABLE');
 const capture_effect_control=await captureEffectControl();
 const receipt={schema:'bce-synthetic-browser-observation/v2',
   classification:'REAL_BROWSER_SYNTHETIC_FIXTURE_ONLY',
   operation,engine,browser_version:browser.version(),
   source_sha:process.env.GITHUB_SHA,independent_fixture_api:independent,
   pairs,unavailable,capture_effect_control,
   same_semantic_outcome:true,counterbalanced_order:true,
   perturbation_statistically_characterized:false,
   source_api_is_synthetic:true,live_profile_used:false,raw_network_retained:false,
   native_F2_F6:'NOT_RUN',mutation_authorized:false,release_admitted:false};
 await writeFile(out+'/'+engine+'-receipt.json',JSON.stringify(receipt,null,2)+'\n');
 console.log('BCE_BROWSER_CAPTURE_TIMELINE_MATCH',JSON.stringify({
  engine,browser_version:browser.version(),pairs:pairs.map(p=>({pair:p.pair,order:p.order,
    ordinary_operation_ms:p.ordinary.operation_elapsed_ms,instrumented_operation_ms:p.instrumented.operation_elapsed_ms,
    ordinary_inclusive_ms:p.ordinary.inclusive_elapsed_ms,instrumented_inclusive_ms:p.instrumented.inclusive_elapsed_ms,
    capture_ms:p.instrumented.visual.capture_elapsed_ms,pre_post_equal:true})),
  unavailable:unavailable.semantic.classification,
  capture_effect_control:capture_effect_control.classification,
  same_semantic_outcome:true,raw_network_retained:false,native_F2_F6:'NOT_RUN'}));
}finally{await browser.close();}
