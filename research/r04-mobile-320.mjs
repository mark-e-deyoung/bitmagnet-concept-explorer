import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
const out=process.env.EVIDENCE, origin='http://127.0.0.1:3086';
await mkdir(out,{recursive:true});
const browser=await chromium.launch();
const receipts=[];
try {
 for(const [w,h,oldBottom] of [[320,700,950.5],[390,844,746.672],[1440,900,680.188]]) {
  const c=await browser.newContext({viewport:{width:w,height:h},isMobile:w<521,hasTouch:w<521,deviceScaleFactor:1,reducedMotion:'reduce'});
  let external=0;
  await c.route('**/*',r=>{if(new URL(r.request().url()).origin===origin)return r.continue();external++;return r.abort()});
  const p=await c.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.goto(origin);await expect(p.locator('#mode')).toContainText('Planning only');
  for(const theme of ['Light','Dark']){
   await p.getByRole('radio',{name:theme+' theme'}).check();await p.evaluate(()=>scrollTo(0,0));
   const m=await p.evaluate(()=>{const q=document.querySelector('#query').getBoundingClientRect();return {top:q.top,bottom:q.bottom,viewport:innerHeight,overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,navMin:Math.min(...Array.from(document.querySelectorAll('.primary-nav a'),a=>a.getBoundingClientRect().height)),themeMin:Math.min(...Array.from(document.querySelectorAll('.theme-picker label'),a=>a.getBoundingClientRect().height)),contextOpen:document.querySelector('#hero-context').open}});
   receipts.push({w,h,theme,...m});console.log(JSON.stringify(receipts.at(-1)));
   await p.screenshot({path:out+'/mobile-'+w+'-'+theme.toLowerCase()+'.png',animations:'disabled'});
   assert(m.overflow<=1);assert(m.navMin>=44);assert(m.themeMin>=44);
   assert(m.bottom<=h,'search field not fully in first viewport: '+JSON.stringify(m));
   if(w>360){assert(m.contextOpen);assert(m.bottom<=oldBottom+16,'wide regression');}
   else assert(!m.contextOpen);
  }
  if(w===320){
   const summary=p.locator('#hero-context summary');
   await summary.focus();await p.keyboard.press('Enter');
   await expect(p.locator('#hero-context')).toHaveAttribute('open','');
   await expect(p.locator('#hero-context .lead')).toBeVisible();
   await expect(p.locator('#hero-context .trust-strip')).toContainText('Read-only queries');
   await p.keyboard.press('Enter');await expect(p.locator('#hero-context')).not.toHaveAttribute('open','');
  }
  const a=await new AxeBuilder({page:p}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22a','wcag22aa']).analyze();
  assert.equal(a.violations.length,0,JSON.stringify(a.violations.map(v=>v.id)));
  await p.locator('#query').focus();await p.keyboard.type('Synthetic title');await p.locator('#submit').press('Enter');await expect(p.locator('#status')).toContainText('Plan generated');
  assert.deepEqual(errors,[]);assert.equal(external,0);await c.close();
 }
} finally {await writeFile(out+'/layout.json',JSON.stringify(receipts,null,2)+'\n');await browser.close();}
console.log('PASS actual application mobile search-first and accessibility');
