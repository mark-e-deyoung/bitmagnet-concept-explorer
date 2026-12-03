import { chromium } from 'playwright';
import { execFileSync, spawn } from 'node:child_process';
import { mkdtemp, mkdir, writeFile, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHash } from 'node:crypto';
const taskBytes=await readFile('docs/ux/vlm-interview-r3.json');
const task=JSON.parse(taskBytes);
const sha=b=>createHash('sha256').update(b).digest('hex');
const out='build/bce-vlm-r3';await mkdir(out,{recursive:true});
const root=await mkdtemp(join(tmpdir(),'bce-vlm-fixture-'));
const manifest=[];
const browser=await chromium.launch({headless:true});
const runtime=browser.version();
let server;
try{
 for(const [variant,pin] of Object.entries(task.source_pins)){
  const dir=join(root,variant);
  await mkdir(join(dir,'web'),{recursive:true});await mkdir(join(dir,'scripts/ux'),{recursive:true});
  const html=execFileSync('git',['show',pin+':web/index.html'],{maxBuffer:2**21});
  const fixture=execFileSync('git',['show',pin+':scripts/ux/fixture-server.mjs'],{maxBuffer:2**21});
  await writeFile(join(dir,'web/index.html'),html);await writeFile(join(dir,'scripts/ux/fixture-server.mjs'),fixture);
  server=spawn(process.execPath,[join(dir,'scripts/ux/fixture-server.mjs')],{env:{...process.env,UX_FIXTURE_PORT:'4187'},stdio:'inherit'});
  try{
   let healthy=false;for(let i=0;i<60;i++){try{healthy=(await fetch('http://127.0.0.1:4187/healthz')).ok;if(healthy)break;}catch{}await new Promise(r=>setTimeout(r,150));}
   if(!healthy)throw Error('fixture not ready');
   for(const viewport of task.factors.viewport){
    const page=await browser.newPage({viewport,deviceScaleFactor:1,colorScheme:'light',reducedMotion:'reduce'});
    try{
     await page.route('**/*',route=>new URL(route.request().url()).origin==='http://127.0.0.1:4187'?route.continue():route.abort());
     await page.goto('http://127.0.0.1:4187/');
     await page.waitForFunction(()=>document.querySelector('#submit')?.textContent==='Run read-only search'&&document.querySelectorAll('#concept-list button').length===2);
     async function frame(state){
      const witness=await page.evaluate(state=>{
       const controls=state==='concept'?[...document.querySelectorAll('#concept-list button')].filter(el=>['Creative work','Edition'].includes(el.textContent.trim())):[document.querySelector('#submit')];
       const targets=controls.filter(Boolean).map(el=>{
        const b=el.getBoundingClientRect(),cs=getComputedStyle(el),hit=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
        return {text:el.textContent.trim(),x:b.x,y:b.y,width:b.width,height:b.height,visible:b.width>0&&b.height>0&&b.x>=0&&b.y>=0&&b.right<=innerWidth+0.5&&b.bottom<=innerHeight+0.5&&cs.visibility==='visible'&&cs.display!=='none'&&!!hit&&el.contains(hit)};
       });
       return {targets,truth:targets.length===(state==='concept'?2:1)&&targets.every(t=>t.visible),scrollY,viewport:[innerWidth,innerHeight]};
      },state);
      const id=variant+'-'+viewport.width+'-'+state;
      const image=await page.screenshot({path:join(out,id+'.png'),animations:'disabled'});
      manifest.push({id,file:id+'.png',source:pin,source_html_sha256:sha(html),fixture_sha256:sha(fixture),browser:runtime,viewport,state,question:task.questions[state],...witness,sha256:sha(image)});
     }
     await page.evaluate(()=>window.scrollTo(0,0));await frame('start');
     await page.locator('#query').fill('creative work');await page.locator('#submit').click();
     await page.waitForFunction(()=>document.querySelector('#status')?.textContent?.includes('Unique observed: 2'));
     await frame('results');
     await page.locator('#concepts').evaluate(el=>el.scrollIntoView({block:'start',behavior:'instant'}));await frame('concept');
    }finally{await page.close();}
   }
  }finally{server.kill();await new Promise(r=>server.once('exit',r));server=null;}
 }
 await writeFile(join(out,'capture.json'),JSON.stringify({task_sha256:sha(taskBytes),browser:runtime,frames:manifest},null,2)+'\n');
 console.log('Captured '+manifest.length+' source-bound actual screenshots');
}finally{if(server)server.kill();await browser.close();await rm(root,{recursive:true,force:true});}
