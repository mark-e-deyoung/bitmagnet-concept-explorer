import assert from 'node:assert/strict';
import {mkdir,writeFile,access} from 'node:fs/promises';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {chromium,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
const [mode,out,arm,cliPath]=process.argv.slice(2);
await mkdir(out,{recursive:true});
const origin='http://127.0.0.1:3086', username='fixture-user', password='fixture-password-long-2026';
const headers={authorization:'Basic '+Buffer.from(username+':'+password).toString('base64'),'content-type':'application/json'};
const browser=await chromium.launch({headless:true});
const cli=promisify(execFile);
async function waitFile(name){for(let i=0;i<180;i++){try{await access(out+'/'+name);return;}catch{}await new Promise(r=>setTimeout(r,500));}throw Error('timeout '+name);}
async function marker(name){await writeFile(out+'/'+name,'ok\n');}
async function open(width,height){
 const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:1,isMobile:width<521,hasTouch:width<521,httpCredentials:{username,password},colorScheme:'light',reducedMotion:'reduce'});
 let external=0;await context.route('**/*',route=>{if(new URL(route.request().url()).origin===origin)return route.continue();external++;return route.abort()});
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto(origin);await expect(page.locator('#mode')).not.toContainText('Checking service capabilities');
 return {context,page,errors,external:()=>external};
}
async function resultShot(page,name){
 await page.evaluate(()=>{const r=document.querySelector('#results'),h=document.querySelector('.site-header');const offset=getComputedStyle(h).position==='sticky'?h.getBoundingClientRect().height:0;window.scrollTo(0,Math.max(0,r.getBoundingClientRect().top+scrollY-offset-8));});
 await page.screenshot({path:out+'/'+name+'.png',animations:'disabled'});
}
try{
 if(mode==='layout'){
  const receipts=[];
  for(const [w,h] of [[320,700],[390,844],[1440,900]]){
   const x=await open(w,h),p=x.page;
   await expect(p.locator('#mode')).toContainText('Planning only');
   for(const theme of ['Light','Dark']){
    await p.getByRole('radio',{name:theme+' theme'}).check();await p.evaluate(()=>scrollTo(0,0));
    const metrics=await p.evaluate(()=>{const q=document.querySelector('#query').getBoundingClientRect();return {query_top:q.top,query_bottom:q.bottom,viewport:innerHeight,overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth),nav_min:Math.min(...Array.from(document.querySelectorAll('.primary-nav a'),a=>a.getBoundingClientRect().height)),theme_min:Math.min(...Array.from(document.querySelectorAll('.theme-picker label'),a=>a.getBoundingClientRect().height))}});
    assert(metrics.overflow<=1);assert(metrics.nav_min>=44);assert(metrics.theme_min>=44);
    receipts.push({width:w,height:h,theme,...metrics});
    await p.screenshot({path:out+'/'+arm+'-'+w+'-'+theme.toLowerCase()+'.png',animations:'disabled'});
   }
   const a=await new AxeBuilder({page:p}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22a','wcag22aa']).analyze();
   assert.equal(a.violations.length,0,JSON.stringify(a.violations.map(v=>v.id)));
   await p.locator('.primary-nav a[href="#search"]').focus();await p.keyboard.press('Enter');
   await expect(p.locator('#query')).toBeVisible();
   await p.locator('#query').focus();await p.keyboard.type('Barsoom');await expect(p.locator('#query')).toHaveValue('Barsoom');
   await p.locator('#submit').press('Enter');await expect(p.locator('#status')).toContainText('Plan generated');
   assert.deepEqual(x.errors,[]);assert.equal(x.external(),0);await x.context.close();
  }
  await writeFile(out+'/'+arm+'.json',JSON.stringify(receipts,null,2)+'\n');console.log(JSON.stringify({arm,receipts}));
 }else{
  assert.equal(mode,'fault');const x=await open(1440,900),p=x.page;
  await expect(p.locator('#submit')).toHaveText('Run read-only search');
  const receipts=[];
  const project=d=>({state:d.state,ids:(d.results||[]).map(r=>r.info_hash).sort(),failures:d.failures||[]});
  async function search(label,expected){
   await p.locator('#query').fill('Barsoom');
   const pending=p.waitForResponse(r=>r.url()===origin+'/api/v1/query/execute',{timeout:30000});
   await p.locator('#submit').press('Enter');const response=await pending;
   assert.equal(response.status(),200);const body=await response.json();const obs=project(body);
   await expect(p.locator('#status')).toContainText('State: '+expected,{timeout:20000});
   assert.equal(obs.state,expected);
   const http=await fetch(origin+'/api/v1/query/execute',{method:'POST',headers,body:JSON.stringify(response.request().postDataJSON())});assert.equal(http.status,200);
   const {stdout}=await cli(cliPath,['-server',origin,'-operation','execute','-query','Barsoom'],{env:{BCE_AUTH_USER:username,BCE_AUTH_PASSWORD:password},timeout:20000});
   const fromHTTP=project(await http.json()),fromCLI=project(JSON.parse(stdout));
   assert.equal(fromHTTP.state,expected);assert.equal(fromCLI.state,expected);
   assert.deepEqual(fromHTTP.ids,obs.ids);assert.deepEqual(fromCLI.ids,obs.ids);
   if(expected==='complete'){assert.equal(obs.ids.length,2);assert.equal(obs.failures.length,0);}
   else {assert.equal(obs.ids.length,0);assert(obs.failures.length>0&&fromHTTP.failures.length>0&&fromCLI.failures.length>0);assert.equal(await p.locator('#direct .item').count(),0);}
   const stateUI=await p.locator('#status').getAttribute('data-ui-state');
   assert.equal(stateUI,expected==='failed'?'error':'ready');
   if(expected==='failed'){await expect(p.locator('#status')).toContainText('no absence inference');for(const id of ['direct','concept','overlap'])await expect(p.locator('#'+id)).toContainText('not a genuine empty result');}
   await resultShot(p,label);
   if(expected==='failed'){await p.locator('#technical-evidence details summary').click();await p.locator('#technical-evidence').scrollIntoViewIfNeeded();await p.screenshot({path:out+'/failure-diagnostics.png',animations:'disabled'});}
   receipts.push({label,state:obs.state,count:obs.ids.length,failures:obs.failures.length,ui_state:stateUI,parity:true});console.log(JSON.stringify(receipts.at(-1)));return obs.ids;
  }
  const first=await search('before-outage','complete');await marker('positive-ready');await waitFile('upstream-stopped');
  await search('during-outage','failed');await marker('failure-ready');await waitFile('upstream-restored');
  assert.deepEqual(await search('after-recovery','complete'),first);
  await p.locator('#query').fill('BCE fictional unmatched control 9999');
  const emptyPending=p.waitForResponse(r=>r.url()===origin+'/api/v1/query/execute');await p.locator('#submit').press('Enter');const empty=await (await emptyPending).json();
  assert.equal(empty.state,'complete');assert.equal((empty.results||[]).length,0);assert.equal((empty.failures||[]).length,0);
  await expect(p.locator('#status')).toContainText('State: complete · Unique observed: 0');await expect(p.locator('#status')).toHaveAttribute('data-ui-state','ready');
  for(const id of ['direct','concept','overlap'])await expect(p.locator('#'+id)).toContainText('No observed results in this bounded query.');
  await resultShot(p,'genuine-empty');receipts.push({label:'genuine-empty',state:'complete',count:0,ui_state:'ready',failures:0});
  assert.deepEqual(x.errors,[]);assert.equal(x.external(),0);await x.context.close();
  await writeFile(out+'/fault.json',JSON.stringify(receipts,null,2)+'\n');console.log('PASS same browser positive outage recovery');
 }
}finally{await browser.close()}
