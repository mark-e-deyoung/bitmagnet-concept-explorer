import {test,expect} from '@playwright/test';
import {writeFile,mkdir} from 'node:fs/promises';
test('R4 native stage action precedes long evidence while preserving authority',async({page},info)=>{
 for(const viewport of [{width:390,height:844},{width:1440,height:900}]){
  await page.setViewportSize(viewport);
  await page.goto('/#concepts',{waitUntil:'domcontentloaded'});
  // Each viewport is a fresh fixture, not a same-document navigation that preserves state.
  await page.reload({waitUntil:'domcontentloaded'});
  await expect(page.locator('#concept-list button')).toHaveCount(2);
  await page.locator('#concepts').evaluate(el=>el.scrollIntoView({block:'start',behavior:'instant'}));
  await expect(page.locator('#concept-prepare')).toBeInViewport();
  await expect(page.locator('#graph-status')).toContainText('not verified CPE authority');
  await expect(page.locator('#projection-provenance')).not.toHaveAttribute('open','');
  await expect(page.locator('#projection-identifiers')).toBeHidden();
  const witness=await page.locator('#concept-prepare').boundingBox();
  expect(witness.y+witness.height).toBeLessThanOrEqual(viewport.height);
  await mkdir('build/r4-compact',{recursive:true});
  await writeFile('build/r4-compact/'+viewport.width+'.json',JSON.stringify({viewport,witness,source:process.env.GITHUB_SHA},null,2));
  await page.screenshot({path:'build/r4-compact/'+viewport.width+'.png'});
  await page.locator('#projection-provenance summary').click();
  await expect(page.locator('#projection-identifiers')).toContainText('public-ux-fixture-only');
  await expect(page.locator('#projection-identifiers')).toContainText('public:creative');
  await page.locator('#projection-provenance summary').click();
  await page.locator('#concept-list button').last().click();
  await expect(page.locator('#query')).toHaveValue('');
  await page.locator('#concept-prepare').click();
  await expect(page.locator('#query')).toHaveValue('Edition');
  await expect(page.locator('#query')).toBeFocused();
 }
});
