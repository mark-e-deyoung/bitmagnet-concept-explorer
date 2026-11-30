import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium,expect} from '@playwright/test';
const [mode,out,cliPath]=process.argv.slice(2);
assert(['no-target','real-upstream'].includes(mode));
await mkdir(out,{recursive:true});
const origin='http://127.0.0.1:3086',username='fixture-user',password='fixture-password-long-2026';
const headers={authorization:'Basic '+Buffer.from(username+':'+password).toString('base64'),'content-type':'application/json'};
let capsResponse;
for(let i=0;i<30;i++){try{capsResponse=await fetch(origin+'/api/v1/capabilities',{headers});if(capsResponse.ok)break;}catch{}await new Promise(r=>setTimeout(r,500));}
assert.equal(capsResponse.status,200);
const caps=await capsResponse.json();
assert.equal(caps.execute,mode==='real-upstream');assert.equal(caps.mutation,false);
assert.notEqual(caps.external_web,true);
const browser=await chromium.launch({headless:true});
const receipts=[];
const project=({state,results,failures})=>({state,ids:results.map(r=>r.info_hash).sort(),failures});
const cli=promisify(execFile);
async function shot(page,name,section){
 if(section)await page.locator(section).scrollIntoViewIfNeeded();else await page.evaluate(()=>scrollTo(0,0));
 await page.screenshot({path:out+'/'+name+'.png',animations:'disabled'});
}
try{
 for(const [device,viewport] of [['desktop',{width:1440,height:900}],['mobile',{width:390,height:844}]]){
  const context=await browser.newContext({viewport,deviceScaleFactor:1,isMobile:device==='mobile',hasTouch:device==='mobile',httpCredentials:{username,password},colorScheme:'light',reducedMotion:'reduce'});
  let external=0;await context.route('**/*',route=>{if(new URL(route.request().url()).origin===origin)return route.continue();external++;return route.abort();});
  const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(origin,{waitUntil:'domcontentloaded'});
  await expect(page.locator('#submit')).toHaveText(mode==='real-upstream'?'Run read-only search':'Plan query');
  await page.addStyleTag({content:'html{scroll-behavior:auto!important}'});
  await shot(page,device+'-light-home');
  await page.getByRole('radio',{name:'Dark theme'}).check();
  await expect(page.locator('html')).toHaveAttribute('data-theme','dark');
  await shot(page,device+'-dark-home');
  await page.getByRole('radio',{name:'Light theme'}).check();
  if(mode==='real-upstream'){
   for(const [label,phrase,count] of [['positive','Barsoom',2],['empty','BCE fictional unmatched control 9999',0]]){
    await page.locator('#query').fill(phrase);
    const pending=page.waitForResponse(r=>r.url()===origin+'/api/v1/query/execute');
    await page.locator('#submit').press('Enter');
    const response=await pending;assert.equal(response.status(),200);
    const doc=await response.json();
    await expect(page.locator('#status')).toContainText('State: complete · Unique observed: '+count);
    const http=await fetch(origin+'/api/v1/query/execute',{method:'POST',headers,body:JSON.stringify(response.request().postDataJSON())});
    assert.equal(http.status,200);
    const {stdout}=await cli(cliPath,['-server',origin,'-operation','execute','-query',phrase],{env:{BCE_AUTH_USER:username,BCE_AUTH_PASSWORD:password},timeout:10000});
    const observed=project(doc);assert.equal(observed.state,'complete');assert.equal(observed.ids.length,count);assert.equal(new Set(observed.ids).size,count);assert.deepEqual(observed.failures,[]);
    assert.deepEqual(project(await http.json()),observed);assert.deepEqual(project(JSON.parse(stdout)),observed);
    await shot(page,device+'-light-'+label,'#results');
    await page.getByRole('radio',{name:'Dark theme'}).check();
    await shot(page,device+'-dark-'+label,'#results');
    await page.getByRole('radio',{name:'Light theme'}).check();
    receipts.push({device,label,state:observed.state,count,parity:true});
   }
  }else{
   const refusal=await fetch(origin+'/api/v1/query/execute',{method:'POST',headers,body:JSON.stringify({query:'Barsoom'})});
   assert.equal(refusal.status,503);
   receipts.push({device,execute:false,mutation:false,noTargetExecuteHTTP:503});
  }
  assert.deepEqual(errors,[]);assert.equal(external,0);
  const overflow=await page.evaluate(()=>Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth));
  receipts.push({device,overflow_css_px:overflow,pageErrors:errors.length,externalRequests:external});
  await context.close();
 }
 await writeFile(out+'/receipt.json',JSON.stringify({mode,source:process.env.REVIEW_SOURCE,image:process.env.RETAINED_IMAGE,synthetic:true,receipts},null,2)+'\n');
 console.log(JSON.stringify({mode,receipts}));
 console.log('PASS actual retained OCI browser evidence '+mode);
}finally{await browser.close();}
