import {expect} from '@playwright/test';
import {writeFile,mkdir} from 'node:fs/promises';
// This is actual screen-reader speech capture with Playwright anchors, NOT
// a full independent blind-user journey. No virtual-screen-reader substitute.
export async function nativeJourney(page,sr,info){
 const receipts=[];let passed=false,firstFailure=null;
 const out='build/native-at';
 await mkdir(out,{recursive:true});
 async function snapshot(id){
  const phrases=await sr.spokenPhraseLog();
  const active=await page.evaluate(()=>({id:document.activeElement?.id||'',role:document.activeElement?.getAttribute('role')||'',text:document.activeElement?.textContent?.trim().slice(0,160)||''}));
  receipts.push({id,phrases,active,capturedAtUtc:new Date().toISOString()});
  await writeFile(out+'/speech.json',JSON.stringify({platform:process.platform,screenReader:sr.name,version:typeof sr.version==='function'?await sr.version():await sr.version,source:process.env.GITHUB_SHA||'local-unpinned',assistedAnchors:true,passed,firstFailure,receipts},null,2));
  await info.attach(id,{body:JSON.stringify({phrases,active},null,2),contentType:'application/json'});
  return phrases.join(' ');
 }
 async function spoken(id,re){
  let result='';
  await expect.poll(async()=>{result=(await sr.spokenPhraseLog()).join(' ');return re.test(result);},{timeout:20000,message:id+' actual spoken output'}).toBe(true);
  await snapshot(id);
 }
 try{
  const calls=[];page.on('request',req=>{if(req.method()==='POST')calls.push(new URL(req.url()).pathname)});
  await page.route('**/*',route=>new URL(route.request().url()).origin==='http://127.0.0.1:4175'?route.continue():route.abort());
  await page.goto('/',{waitUntil:'load'});
  await expect(page.locator('#submit')).toHaveText('Run read-only search');
  await expect(page.locator('#concept-list button')).toHaveCount(2);
  await sr.navigateToWebContent();
  // Actual SR heading navigation, bounded even if setup/cursor is incorrect.
  await sr.clearSpokenPhraseLog();
  for(let i=0;i<20;i++){
   await sr.nextHeading();
   if(/Find what.s in the index|Search indexed metadata|Search results/i.test((await sr.spokenPhraseLog()).join(' ')))break;
  }
  await spoken('01-heading-navigation',/Find what.s in the index|Search indexed metadata|Search results/i);
  // Anchor with browser focus, then type and activate using actual SR keyboard.
  // Native receipt proved query already had DOM focus before the attempted focus().
  // Move to submit and use the real reader keyboard to create a fresh focus transition.
  const query=page.locator('#query'),submit=page.locator('#submit');await submit.focus();
  await expect(submit).toBeFocused();await sr.clearSpokenPhraseLog();
  await sr.press('Shift+Tab');await expect(query).toBeFocused();
  await spoken('02-search-field-label',/Search phrase/i);
  await sr.clearSpokenPhraseLog();
  await sr.type('creative work');
  await expect(query).toHaveValue('creative work');
  await sr.clearSpokenPhraseLog();
  await sr.press('Enter');
  await expect(page.locator('#status')).toContainText('Unique observed: 2',{timeout:20000});
  await expect(page.locator('#query-announcement')).toHaveText('Search complete. 2 records found in this bounded response.');
  await spoken('03-search-outcome',/Search complete[.,]?\s*(?:2|two) records found/i);
  await expect(page.locator('#results-heading')).toBeFocused();
  // Anchor native concept control without opening the optional graph.
  await sr.clearSpokenPhraseLog();
  await expect(page.locator('#concept-visual')).not.toHaveAttribute('open','');
  const edition=page.getByRole('button',{name:'Edition',exact:true});await edition.focus();
  await spoken('04-native-concept-label',/Edition/i);
  await sr.clearSpokenPhraseLog();await sr.press('Enter');
  await expect(edition).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('#concept-detail')).toContainText('Selected provisional concept: Edition');
  await expect(query).toHaveValue('creative work');
  await spoken('05-concept-selected',/Edition|selected|pressed/i);
  const before=calls.length;
  await sr.clearSpokenPhraseLog();await page.locator('#concept-prepare').focus();
  await spoken('06-prepare-label',/Prepare search from selected concept/i);
  await sr.clearSpokenPhraseLog();await sr.press('Enter');
  await expect(query).toBeFocused();await expect(query).toHaveValue('Edition');
  await spoken('07-prepare-returns-focus',/Search phrase|Edition/i);
  expect(calls.length).toBe(before);
  // A distinct partial-zero receipt must not be announced as absence or success.
  await page.route('**/api/v1/query/execute',route=>route.fulfill({json:{state:'partial',results:[],track_counts:{direct:0,concept:0},failures:[],warnings:[]}}));
  await sr.clearSpokenPhraseLog();await sr.press('Enter');
  await expect(page.locator('#query-announcement')).toHaveText('Search incomplete. 0 records returned. Absence not established.');
  await spoken('08-partial-not-absence',/Search incomplete[.,]?\s*(?:0|zero) records returned[.,]?\s*Absence not established/i);
  passed=true;
 }catch(e){firstFailure=String(e);throw e;}
 finally{try{await snapshot('terminal');}catch(e){await writeFile(out+'/capture-error.txt',String(e));}}
}
