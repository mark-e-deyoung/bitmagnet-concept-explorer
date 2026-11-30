import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium,expect} from '@playwright/test';
const out=process.env.EVIDENCE, origin='http://127.0.0.1:3086';
await mkdir(out,{recursive:true});
const browser=await chromium.launch(), receipts=[];
const synthetic={title:'Synthetic public test record',info_hash:'0123456789abcdef0123456789abcdef01234567',content_type:'ebook',languages:['en'],tracks:['direct'],matched_queries:['Synthetic']};
try {
 for(const [w,h] of [[390,844],[1440,900]]) {
  const c=await browser.newContext({viewport:{width:w,height:h},isMobile:w<521,hasTouch:w<521,reducedMotion:'reduce'});
  let external=0, reply={},executions=0;
  await c.route('**/*',async r=>{
   const u=new URL(r.request().url());
   if(u.origin!==origin){external++;return r.abort();}
   if(u.pathname==='/api/v1/capabilities')return r.fulfill({json:{execute:true}});
   if(u.pathname==='/api/v1/query/execute'){executions++;assert.equal(r.request().method(),'POST');return r.fulfill({json:reply});}
   return r.continue();
  });
  const p=await c.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.goto(origin);await expect(p.locator('#submit')).toHaveText('Run read-only search');
  for(const [label,state,rows,ui] of [['partial','partial',[synthetic],'partial'],['unknown','unknown',[],'error'],['missing',undefined,[],'error'],['complete','complete',[],'ready']]){
   reply={state,results:rows,track_counts:{direct:rows.length,concept:0},failures:state==='partial'?[{source:'synthetic-fixture',error:'injected failure'}]:[]};
   await p.locator('#query').fill('Synthetic '+label);await p.locator('#submit').press('Enter');
   await expect(p.locator('#status')).toHaveAttribute('data-ui-state',ui);
   await expect(p.locator('#submit')).toBeEnabled();
   const status=await p.locator('#status').textContent();
   assert.equal(await p.locator('#direct .item').count(),rows.length);
   if(rows.length)await expect(p.locator('#direct')).toContainText(synthetic.title);
   if(state!=='complete'){
    assert.match(status,/no absence inference/i);
    await expect(p.locator('#concept')).not.toContainText('No observed results in this bounded query.');
    await expect(p.locator('#overlap')).not.toContainText('No observed results in this bounded query.');
   }else{
    assert.doesNotMatch(status,/no absence inference/i);
    await expect(p.locator('#direct')).toContainText('No observed results in this bounded query.');
   }
   await p.locator('#status').scrollIntoViewIfNeeded();
   await p.screenshot({path:out+'/state-'+w+'-'+label+'.png',animations:'disabled'});
   receipts.push({w,h,label,state:state??null,ui,rows:rows.length,status,fixture:'browser-response-injection'});console.log(JSON.stringify(receipts.at(-1)));
  }
  assert.equal(executions,4);assert.deepEqual(errors,[]);assert.equal(external,0);await c.close();
 }
} finally {await writeFile(out+'/states.json',JSON.stringify(receipts,null,2)+'\n');await browser.close();}
console.log('PASS controlled HTTP response UI states; not upstream runtime or semantic acceptance');
