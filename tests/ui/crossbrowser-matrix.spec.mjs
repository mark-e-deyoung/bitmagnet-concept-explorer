import {readFile} from 'node:fs/promises';
import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

async function open(page){
 const errors=[];
 page.on('pageerror',err=>errors.push(err.message));
 // Explicit all-tools compatibility mode covers the complete legacy control matrix.
 await page.goto('/#all-tools',{waitUntil:'domcontentloaded'});
 await page.addStyleTag({content:'html{scroll-behavior:auto!important}'});
 await expect(page.locator('#concept-list button')).toHaveCount(2);
 await page.locator('#concept-visual > summary').click();
 await page.locator('#observed-visual > summary').click();
 return errors;
}
const reflow=async(page,label)=>{
 const excess=await page.evaluate(()=>Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth));
 expect(excess,label+': body must reflow without horizontal scroll').toBeLessThanOrEqual(1);
};

test('real-source-shaped synthetic journey: search, selected graph, facet source counts, screenshot [real-synthetic-journey]',async({page},info)=>{
 const errors=await open(page);
 const node=page.locator('#concept-graph .graph-node[data-id="public:edition"]');
 await node.focus();
 await page.keyboard.press('Enter');
 await expect(node).toHaveAttribute('aria-pressed','true');
 await expect(node).toBeFocused();
 await expect(page.locator('#query')).toHaveValue('');
 await page.locator('#concept-prepare').click();
 await expect(page.getByRole('textbox',{name:'Search phrase',exact:true})).toHaveValue('Edition');
 await page.locator('#submit').scrollIntoViewIfNeeded();
 await page.locator('#submit').click();
 await expect(page.locator('#status')).toContainText('Unique observed: 2');
 await expect(page.locator('#status')).toHaveAttribute('data-ui-state','ready');
 await expect(page.locator('#observed-list button')).toHaveCount(2);
 await page.locator('#observed-list button').last().click();
 await expect(page.locator('#observed-items')).toContainText('Assessment eligibility: NO');
 await page.locator('#native-facet-button').click();
 await expect(page.locator('#native-facet-data details')).toHaveCount(3);
 await expect(page.locator('#native-facet-status')).toContainText('estimate');
 await page.locator('#native-facet-data details').first().locator('summary').click();
 await expect(page.locator('#native-facet-data details').first()).toHaveAttribute('open','');
 const a=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22a','wcag22aa']).analyze();
 expect(a.violations,a.violations.map(x=>x.id+' '+x.description).join('; ')).toEqual([]);
 expect(errors).toEqual([]);
 await reflow(page,info.project.name);
 await page.screenshot({path:'build/playwright-crossbrowser-results/'+info.project.name+'-populated.png',fullPage:true});
 await info.attach('populated-source-evidence-'+info.project.name,{path:'build/playwright-crossbrowser-results/'+info.project.name+'-populated.png',contentType:'image/png'});
});

test('theme, reduced motion and multilingual script content retain semantic parity [theme-and-motion-parity]',async({page})=>{
 await open(page);
 await page.getByRole('radio',{name:'Dark theme'}).check();
 await expect(page.locator('html')).toHaveAttribute('data-theme','dark');
 await page.reload();
 await expect(page.getByRole('radio',{name:'Dark theme'})).toBeChecked();
 await page.getByRole('radio',{name:'System theme'}).check();
 await expect(page.locator('html')).not.toHaveAttribute('data-theme',/.+/);
 await page.locator('#concept-visual > summary').click();
 await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});
 const dark=await page.locator('#concept-graph .graph-node-shape').first().evaluate(el=>getComputedStyle(el).fill);
 await page.emulateMedia({colorScheme:'light',reducedMotion:'reduce'});
 const light=await page.locator('#concept-graph .graph-node-shape').first().evaluate(el=>getComputedStyle(el).fill);
 expect(dark).not.toBe(light);
 const selected=page.locator('#concept-list button').first();
 await selected.click();
 await expect(selected).toHaveAttribute('aria-pressed','true');
 await page.locator('#concept-prepare').click();
 await expect(page.locator('#terms')).toHaveValue(/kreatives Werk/);
 await expect(page.locator('#terms')).toHaveValue(/งานสร้างสรรค์/);
 await expect(page.getByRole('textbox',{name:'Search phrase',exact:true})).toHaveValue('Creative work');
 await reflow(page,'system media+language');
});

test('narrow equivalent 400%-reflow and keyboard traversable graph',async({page})=>{
 await page.setViewportSize({width:320,height:700});
 await open(page);
 await reflow(page,'320 CSS px / 400%-equivalent reflow');
 const region=page.getByRole('region',{name:'Scrollable provisional concept diagram'});
 const dims=await region.evaluate(el=>({width:el.clientWidth,scroll:el.scrollWidth}));
 expect(dims.scroll).toBeLessThanOrEqual(dims.width+1);
 await expect(page.locator('#concept-graph')).toHaveAttribute('data-sparse','true');
 await region.focus();
 await expect(region).toBeFocused();
 await region.press('ArrowRight');
 const first=page.locator('#concept-graph .graph-node').first();
 await first.focus();
 await page.keyboard.press(' ');
 await expect(first).toHaveAttribute('aria-pressed','true');
 await expect(first).toBeFocused();

 const nodes=Array.from({length:6},(_,index)=>({
   id:'synthetic-'+index,label:'Synthetic '+index,definition:'Public fixture',
   relations:index?[{predicate:'subclass_of',target_id:'synthetic-0'}]:[]
 }));
 await page.route('**/api/v1/concepts',route=>route.fulfill({json:{
   snapshot_id:'dense-public-fixture',digest:'sha256:'+'a'.repeat(64),concepts:nodes
 }}));
 await page.reload();
 await expect(page.locator('#concept-list button')).toHaveCount(6);
 // Reload may preserve native disclosure state. Observe it before using the
 // user-facing summary so we never accidentally close an already open map.
 const disclosure=page.locator('#concept-visual');
 const wasOpen=await disclosure.evaluate(el=>el.open);
 console.log('dense-graph disclosure after reload:',wasOpen?'open':'closed');
 if(!wasOpen) await disclosure.locator('summary').click();
 await expect(disclosure).toHaveAttribute('open','');
 await expect(region).toBeVisible();
 const dense=await region.evaluate(el=>({width:el.clientWidth,scroll:el.scrollWidth}));
 expect(dense.scroll).toBeGreaterThan(dense.width);
 await reflow(page,'dense graph at 320 CSS px');
});

test('source unavailable and blocked external consent cannot impersonate empty results [source-unavailable-and-consent]',async({page})=>{
 await open(page);
 await page.route('**/api/v1/query/execute',route=>route.fulfill({
  status:503,contentType:'application/json',body:JSON.stringify({error:'synthetic upstream is unavailable'})}));
 await page.getByRole('textbox',{name:'Search phrase',exact:true}).fill('creative work');
 await page.locator('#submit').click();
 await expect(page.locator('#status')).toHaveAttribute('data-ui-state','error');
 await expect(page.locator('#status')).toContainText('Query failed');
 await expect(page.locator('#details')).toContainText('No absence inference');
 await page.locator('#sweep-web').check();
 await page.locator('#sweep-plan').click();
 await expect(page.locator('#sweep-status')).toContainText('requires a separate consent');
 await expect(page.locator('#sweep-status')).not.toContainText('No results found');
});

test('navigation, skip-link, example queries, and JSON API links integrity [navigation-skip-link-and-api-links]',async({page,request})=>{
 await open(page);
 // Skip link focus and activation
 const skip=page.locator('.skip-link');
 await skip.focus();
 await expect(skip).toBeFocused();
 await page.keyboard.press('Enter');
 await expect(page.locator('#main-content')).toBeFocused();

 // Brand link accessible name matches visible text
 const brand=page.locator('.product-brand');
 await expect(brand).toHaveAttribute('href','#top');
 await expect(brand).toContainText('Concept Explorer');

 // Primary nav anchors point to present targets
 for(const hash of ['#search','#results','#concepts','#sweep']){
  const navItem=page.locator(`.primary-nav a[href="${hash}"]`);
  await expect(navItem).toHaveCount(1);
  await expect(page.locator(hash)).toBeVisible();
 }

 // Example query buttons populate search input without auto-submitting
 for(const item of [{query:'Fedora'},{query:'A Princess of Mars'},{query:'Ubuntu'}]){
  const btn=page.locator(`.examples button[data-query="${item.query}"]`);
  await btn.click();
  await expect(page.locator('#query')).toHaveValue(item.query);
  await expect(page.locator('#query')).toBeFocused();
 }

 // JSON API links have valid hrefs and return expected schema contracts
 const capRes=await request.get('/api/v1/capabilities');
 expect(capRes.status()).toBe(200);
 const capJson=await capRes.json();
 expect(capJson.execute).toBe(true);

 const concRes=await request.get('/api/v1/concepts');
 expect(concRes.status()).toBe(200);
 const concJson=await concRes.json();
 expect(concJson.concepts.length).toBeGreaterThan(0);
});

test('advanced search options serialize exact request payload and reject unpushed facet filters [advanced-search-payload-verification]',async({page})=>{
 await open(page);
 const details=page.locator('#advanced-settings');
 await details.locator('summary').click();
 await expect(details).toHaveAttribute('open','');

 await page.locator('#query').fill('Advanced payload inspection');
 await page.locator('#terms').fill('first line expansion\nsecond line expansion');
 await page.locator('#languages').fill('en, de, th');
 await page.locator('#media').selectOption('software');
 await page.locator('#minseeders').fill('5');
 await page.locator('#minleechers').fill('2');
 await page.locator('#adult').selectOption('no');
 await page.locator('#sort').selectOption('seeders_desc');
 await page.locator('#group').selectOption('media_type');
 await page.locator('#web').check();

 let capturedPayload=null;
 await page.route('**/api/v1/query/execute',async route=>{
  capturedPayload=route.request().postDataJSON();
  await route.fulfill({
   status:200,contentType:'application/json',
   body:JSON.stringify({
    state:'complete',read_only:true,results:[],track_counts:{direct:0,concept:0},failures:[],warnings:[]
   })
  });
 });

 await page.locator('#submit').click();
 await expect(page.locator('#status')).toContainText('Unique observed: 0');

 expect(capturedPayload).not.toBeNull();
 expect(capturedPayload.query).toBe('Advanced payload inspection');
 expect(capturedPayload.expansions).toEqual([
  {term:'first line expansion',provenance:'manual-unverified'},
  {term:'second line expansion',provenance:'manual-unverified'}
 ]);
 expect(capturedPayload.filters.languages).toEqual(['en','de','th']);
 expect(capturedPayload.filters.content_types).toEqual(['software']);
 expect(capturedPayload.filters.min_seeders).toBe(5);
 expect(capturedPayload.filters.min_leechers).toBe(2);
 expect(capturedPayload.filters.adult_metadata).toBe('no');
 expect(capturedPayload.sort).toBe('seeders_desc');
 expect(capturedPayload.group_by).toBe('media_type');
 expect(capturedPayload.include_web).toBe(true);

 // Pushdown guard: active min-peer and non-any adult filter must block native facet aggregation
 await page.locator('#native-facet-button').click();
 await expect(page.locator('#native-facet-status')).toContainText('Clear min-peer and source-adult filters first');
 await expect(page.locator('#native-facet-status')).toHaveAttribute('data-ui-state','blocked');

 // Once filters are cleared, facet aggregation proceeds
 await page.locator('#minseeders').fill('');
 await page.locator('#minleechers').fill('');
 await page.locator('#adult').selectOption('any');
 await page.locator('#native-facet-button').click();
 await expect(page.locator('#native-facet-status')).toContainText('estimate');
 await expect(page.locator('#native-facet-data details.facet-group')).toHaveCount(3);
});

test('concept filter input, inclusion checkbox opt-in, and keyboard node selection [concept-filter-and-selection-optin]',async({page})=>{
 await open(page);
 // Concept filter only narrows choices. Explicit selection and preparation are separate.
 await page.locator('#concept-filter').fill('edition');
 await expect(page.locator('#concept-list button')).toHaveCount(1);
 await expect(page.locator('#query')).toHaveValue('');
 await page.locator('#concept-list button').first().click();
 await expect(page.locator('#concept-detail')).toHaveText('Selected: Edition');
 await expect(page.locator('#query')).toHaveValue('');
 await page.locator('#concept-prepare').click();
 await expect(page.locator('#query')).toHaveValue('Edition');

 // Include concept lexicalizations opt-in
 await page.locator('#use-concept').check();
 let captured=null;
 await page.route('**/api/v1/query/execute',async route=>{
  captured=route.request().postDataJSON();
  await route.fulfill({
   status:200,contentType:'application/json',
   body:JSON.stringify({state:'complete',read_only:true,results:[],track_counts:{direct:0,concept:0},failures:[],warnings:[]})
  });
 });
 await page.locator('#submit').click();
 expect(captured.concept_ids).toEqual(['public:edition']);

 // Opt out
 await page.locator('#use-concept').uncheck();
 await page.locator('#submit').click();
 expect(captured.concept_ids).toEqual([]);

 // Accessible concept list alternative button selection
 await page.locator('#concept-filter').fill('');
 const creativeBtn=page.locator('#concept-list button').filter({hasText:'Creative work'});
 await creativeBtn.click();
 await expect(creativeBtn).toHaveAttribute('aria-pressed','true');
 await expect(page.locator('#query')).toHaveValue('Edition');
 await page.locator('#concept-prepare').click();
 await expect(page.locator('#query')).toHaveValue('Creative work');
});

test('infohash clipboard copy success, fallback permission handling, and sovereign model hypotheses [hash-clipboard-copy-and-sovereign-hypotheses]',async({page})=>{
 await open(page);await page.locator('#query').fill('creative work');
 await page.locator('#submit').scrollIntoViewIfNeeded();
 await page.locator('#submit').click();
 await expect(page.locator('#status')).toContainText('Unique observed: 2');

 await page.locator('.record-details summary').first().click();
 const copyBtn=page.locator('.hash-copy').first();
 await expect(copyBtn).toBeVisible();

 // Trigger clipboard copy interaction: handles both headless container fallback
 // ('Select text') and writeText resolution ('Copied') across varying browser OS grants.
 await copyBtn.click();
 await expect(copyBtn).toHaveText(/Copied|Select text/);

 const copyNotice = page.locator('.hash-row .sr-only[role="status"]').first();
 await expect(copyNotice).toContainText(/Infohash copied|Copy unavailable/);

 // Sovereign hypothesis opt-in button
 const sovereignBtn=page.locator('#observed-items button').first();
 await expect(sovereignBtn).toContainText('Ask sovereign model for hypotheses');
 await expect(page.locator('#observed-items pre.muted').first()).toBeHidden();
 await sovereignBtn.click();
 await expect(page.locator('#observed-items pre.muted').first()).toBeVisible();
 await expect(page.locator('#observed-items pre.muted').first()).toContainText('UNVERIFIED MODEL HYPOTHESES');
});

test('multilingual sweep planning, bounded execution, budget limits, and consent authorization enforcement [multilingual-sweep-plan-and-execution]',async({page},info)=>{
 await open(page);await page.locator('#query').fill('creative work');
 await page.locator('#concept-descendants').check();
 await page.locator('#concept-add-expansion').click();
 const staged=await page.locator('#concept-expansion-ids').inputValue();
 expect(staged).toBe('public:creative, public:edition');
 await page.locator('#concept-add-include').click();
 await expect(page.locator('#sweep-include-concepts')).toHaveValue(staged);
 await page.locator('#concept-add-exclude').click();
 await expect(page.locator('#sweep-include-concepts')).toHaveValue('');
 await expect(page.locator('#sweep-exclude-concepts')).toHaveValue(staged);
 await page.locator('#sweep-languages').fill('en,de,th');
 await page.locator('#sweep-local-budget').fill('6');
 await page.locator('#sweep-external-budget').fill('2');

 // Limits lookup
 await page.locator('#sweep-limits').click();
 await expect(page.locator('#sweep-status')).toContainText('SearXNG JSON budget');
 await expect(page.locator('#sweep-details')).toContainText('max_searxng_json_requests_per_hour');

 // The sweep reuses availability controls and exposes optional evidence views.
 await page.locator('#sweep-include-concepts').fill('public:creative');
 await page.locator('#sweep-exclude-concepts').fill('public:edition');
 await page.locator('#sweep-genre').fill('documentary');
 await page.locator('#sweep-metadata-kind').selectOption('actor');
 await page.locator('#sweep-metadata-term').fill('Fictional Actor');
 await page.locator('#sweep-inspect-files').check();
 await page.locator('#sweep-file-limit').fill('2');
 await page.locator('#advanced-settings > summary').click();
 await expect(page.locator('#advanced-settings')).toHaveAttribute('open','');
 await page.locator('#sort').selectOption('seeders_desc');
 await page.locator('#group').selectOption('concept');
 await page.locator('#minseeders').fill('1');
 const planned=page.waitForRequest(request=>request.url().endsWith('/api/v1/sweeps/plan'));
 // Plan preview without external search
 await page.locator('#sweep-plan').click();
 expect((await planned).postDataJSON()).toMatchObject({
  concept_ids:staged.split(', '),sort:'seeders_desc',group_by:'concept',filters:{min_seeders:1,genres:['documentary']},
  file_inspection:{max_torrents:2},metadata_terms:[{kind:'actor',term:'Fictional Actor'}],
  concept_view:{include:['public:creative'],exclude:['public:edition']}
 });
 await expect(page.locator('#sweep-status')).toContainText('Plan ready');
 await expect(page.locator('#sweep-details')).toContainText('bitmagnet_queries');

 // Execution with external search and consent
 await page.route('**/api/v1/sweeps/execute',route=>route.fulfill({json:{
  state:'partial',plan:{file_inspection:{max_torrents:2},bitmagnet_queries:[{term:'film'},{term:'other title'},{term:'failed title'}]},
  bitmagnet:{
   results:[{info_hash:'fixture',title:'Fictional film'},{info_hash:'empty',title:'Fictional package'}],
   coverage:[{term:'film',returned:2},{term:'other title',returned:0}],
   term_failures:[{term:'failed title',reason:'upstream_error'}]
  },
  file_inspection:{state:'complete',omitted_torrents:2,torrents:[
   {info_hash:'fixture',seeders:5,state:'complete',has_more:false,
    files:[{path:'Fictional/DETAILS.NFO',size:64,descriptor_kind:'release_notes'}]},
   {info_hash:'empty',state:'complete',has_more:false,listing_outcome:'empty',files:[]}
  ]}
 }}));
 await page.locator('#sweep-web').check();
 await page.locator('#sweep-consent').check();
 await page.locator('#sweep-run').click();
 await expect(page.locator('#sweep-status')).toContainText('Sweep state: partial');
 await expect(page.locator('#sweep-status')).toContainText('2/3 Bitmagnet queries completed');
 await expect(page.locator('#sweep-status')).toContainText('1 with zero rows');
 await expect(page.locator('#sweep-status')).toContainText('1 failed or canceled');
 await expect(page.locator('#sweep-file-evidence')).toContainText('The returned package has an empty file list.');
 await expect(page.locator('#sweep-file-evidence')).toContainText('DETAILS.NFO');
 await expect(page.locator('#sweep-file-evidence')).toContainText('5 observed seeders');
 await expect(page.getByRole('list',{name:'Bitmagnet query outcomes'})).toContainText('other title · Zero rows');
 await expect(page.getByRole('list',{name:'Bitmagnet query outcomes'})).toContainText('failed title · Query failed or canceled');
 await page.getByRole('button',{name:'Stage inspection of up to 3 packages'}).click();
 await expect(page.locator('#sweep-file-limit')).toHaveValue('3');
 await expect(page.locator('#sweep-status')).toContainText('Execute the sweep to inspect again.');

 const graph=page.locator('#concept-graph');
 const fits=await graph.evaluate(svg=>svg.getBoundingClientRect().width <= svg.parentElement.clientWidth+1);
 expect(fits).toBe(true);
 await reflow(page,'branch controls');
 const screenshot=info.outputPath('branch-explorer.png');
 await page.locator('#concepts').screenshot({path:screenshot});
 await info.attach('branch-explorer',{path:screenshot,contentType:'image/png'});


});

test('secondary diagnostics disclosure, raw evidence inspection, and WCAG axe compliance on populated state [diagnostics-disclosure-and-wcag-axe]',async({page})=>{
 await open(page);await page.locator('#query').fill('creative work');
 await page.locator('#submit').click();
 await expect(page.locator('#status')).toHaveAttribute('data-ui-state','ready');

 // Diagnostics disclosure
 const diagDetails=page.locator('#technical-evidence details.advanced');
 await diagDetails.locator('summary').click();
 await expect(diagDetails).toHaveAttribute('open','');
 await expect(page.locator('#details')).toContainText('track_counts');

 // Observed graph node selection
 const observedNode=page.locator('#observed-graph .graph-node').first();
 await observedNode.click();
 await expect(observedNode).toHaveAttribute('aria-pressed','true');

 // Axe WCAG full scan on populated state
 const a11y=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22a','wcag22aa']).analyze();
 expect(a11y.violations,a11y.violations.map(x=>x.id+' '+x.description).join('; ')).toEqual([]);
 await reflow(page,'diagnostics populated');
});

test('availability visual candidate preserves both time axes [availability-visual-rdte]',async({page},info)=>{
 const candidate=await readFile(new URL('../../testdata/visual-rdte/availability-timeline.html',import.meta.url),'utf8');
 await page.setContent(candidate);
 await expect(page.locator('#outcome')).toHaveText('Covered by the recorded claim');
 await page.locator('#valid').focus();
 await page.keyboard.press('Tab');
 await expect(page.locator('#known')).toBeFocused();
 await page.locator('#known').selectOption('2026-04-16');
 await expect(page.locator('[data-axis="known"][data-selected="true"]')).toHaveText('Apr 16');
 await expect(page.locator('#known')).toHaveValue('2026-04-16');
 await expect(page.locator('#outcome')).toHaveText('Outside the recorded effective interval');
 await expect(page.locator('#effective')).toHaveText('2026-04-07');
 await page.locator('#valid').selectOption('2026-04-09');
 await expect(page.locator('#outcome')).toHaveText('Covered by the recorded claim');
 await page.locator('#known').selectOption('2026-04-06');
 await expect(page.locator('#outcome')).toHaveText('No claim recorded by this date');
 await reflow(page,'availability visual');
 const accessibility=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
 expect(accessibility.violations).toEqual([]);
 await page.locator('#known').selectOption('2026-04-16');
 await page.locator('#valid').selectOption('2026-04-05');
 const screenshot=info.outputPath('availability-visual.png');
 await page.screenshot({path:screenshot,fullPage:true});
 await info.attach('availability-visual',{path:screenshot,contentType:'image/png'});
 await page.emulateMedia({colorScheme:'dark'});
 const dark=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
 expect(dark.violations).toEqual([]);
 const darkScreenshot=info.outputPath('availability-visual-dark.png');
 await page.screenshot({path:darkScreenshot,fullPage:true});
 await info.attach('availability-visual-dark',{path:darkScreenshot,contentType:'image/png'});
});

test('sweep evidence console stages a bounded second look [sweep-evidence-visual-rdte]',async({page},info)=>{
 const candidate=await readFile(new URL('../../testdata/visual-rdte/sweep-evidence-console.html',import.meta.url),'utf8');
 await page.setContent(candidate);
 const action=page.getByRole('button',{name:'Inspect up to 3 packages'});
 await expect(action).toBeDisabled();
 await expect(page.getByText('Query failed')).toBeVisible();
 await expect(page.getByText('Zero rows')).toBeVisible();
 await page.getByRole('button',{name:'Unresolved film'}).click();
 await expect(page.locator('#detail')).toContainText('Expected video format absent');
 await expect(page.locator('#detail')).toContainText('1 package inspected');
 await expect(action).toBeEnabled();
 await action.focus();
 await page.keyboard.press('Enter');
 await expect(page.locator('#detail')).toContainText('3 packages inspected');
 await expect(page.locator('#detail')).toContainText('1 format and filename candidate');
 await expect(action).toBeDisabled();
 await page.getByRole('button',{name:'Archive special'}).click();
 await expect(page.locator('#detail')).toContainText('Empty file list');
 await expect(action).toBeDisabled();
 await page.getByRole('button',{name:'Unresolved film'}).click();
 await expect(page.locator('#detail')).toContainText('3 packages inspected');
 await reflow(page,'sweep evidence console');
 const accessibility=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
 expect(accessibility.violations).toEqual([]);
 const screenshot=info.outputPath('sweep-evidence-console.png');
 await page.screenshot({path:screenshot,fullPage:true});
 await info.attach('sweep-evidence-console',{path:screenshot,contentType:'image/png'});
 await page.emulateMedia({colorScheme:'dark'});
 const dark=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
 expect(dark.violations).toEqual([]);

});


test('R1 task-first search and evidence group selection [journey-recovery-r1]',async({page},info)=>{
 await page.goto('/',{waitUntil:'domcontentloaded'});
 await expect(page.locator('#submit')).toHaveText('Run read-only search');
 const query=page.locator('#query'), submit=page.locator('#submit');
 const common=page.locator('.quick-filters');
 await expect(query).toBeVisible();
 await expect(common.locator('#media')).toBeVisible();
 await expect(common.locator('#languages')).toBeVisible();
 await expect(common.locator('#sort')).toBeVisible();
 await expect(page.locator('#advanced-settings')).not.toHaveAttribute('open','');
 const viewport=page.viewportSize();
 const box=await submit.boundingBox();
 expect(box.y+box.height,'primary action must fit first viewport').toBeLessThanOrEqual(viewport.height);
 await expect(page.locator('#concept-list button')).toHaveCount(2);
 await expect(query).toHaveValue('');
 await expect(page.locator('#terms')).toHaveValue('');
 await page.screenshot({path:info.outputPath('r2-01-start.png'),fullPage:false});
 const outbound=[];
 page.on('request',req=>{if(req.method()==='POST')outbound.push(new URL(req.url()).pathname)});
 await query.fill('creative work');
 await submit.click();
 await expect(page.locator('#status')).toContainText('Unique observed: 2');
 await expect(page.locator('#direct article')).toHaveCount(1);
 await expect(page.locator('#overlap article')).toHaveCount(1);
 await expect(page.locator('#result-groups')).toBeVisible();
 const groups=page.locator('[data-result-track]');
 for(const group of await groups.all())await expect(group).toBeVisible();
 await expect(page.locator('#results-heading')).toBeFocused();
 await expect(page.locator('#request-context')).toContainText('Submitted: creative work · Local only');
 await expect(page.locator('#direct article strong').first()).toBeInViewport();
 await page.screenshot({path:info.outputPath('r2-02-results.png'),fullPage:false});
 const before=outbound.slice();
 await page.getByRole('radio',{name:'Shared',exact:true}).check();
 await expect(page.locator('[data-result-track="overlap"]')).toBeVisible();
 await expect(page.locator('[data-result-track="direct"]')).toBeHidden();
 await expect(page.locator('[data-result-track="concept"]')).toBeHidden();
 expect(outbound).toEqual(before);
 await expect(page.locator('#overlap article strong').first()).toBeInViewport();
 await page.screenshot({path:info.outputPath('r2-03-shared.png'),fullPage:false});
 await page.getByRole('radio',{name:'All groups',exact:true}).check();
 for(const group of await groups.all())await expect(group).toBeVisible();
 await page.getByRole('radio',{name:'Expanded only',exact:true}).check();
 await submit.click();
 await expect(page.getByRole('radio',{name:'All groups',exact:true})).toBeChecked();
 await expect(page.locator('#status')).toContainText('Unique observed: 2');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
 await page.getByRole('radio',{name:'Dark theme'}).check();
 await page.locator('#results-heading').evaluate(el=>el.scrollIntoView({block:'start',behavior:'instant'}));
 await expect(page.locator('#direct article strong').first()).toBeInViewport();
 await page.screenshot({path:info.outputPath('r2-04-dark.png'),fullPage:false});
 await page.locator('#edit-search').click();
 await expect(query).toBeFocused();
 await expect(query).toHaveValue('creative work');
});


test('R2 partial and failed receipts never masquerade as successful empty search [journey-recovery-r2-state]',async({page},info)=>{
 await open(page);await expect(page.locator('#submit')).toHaveText('Run read-only search');
 const query=page.locator('#query'),submit=page.locator('#submit'),status=page.locator('#status');
 await query.fill('partial fixture');
 let state='partial';
 await page.route('**/api/v1/query/execute',route=>route.fulfill({json:{state,results:[],track_counts:{direct:0,concept:0},failures:[{source:'synthetic',message:'unavailable'}],warnings:[]}}));
 await submit.click();await expect(status).toHaveAttribute('data-ui-state','blocked');
 await expect(status).toContainText('Incomplete evidence');
 await expect(page.locator('#direct')).toContainText('incomplete response');
 await expect(page.locator('#external')).toHaveText('Not requested for this search.');
 await page.screenshot({path:info.outputPath('r2-05-partial.png'),fullPage:false});
 await page.locator('#edit-search').click();await query.fill('edited but not submitted');
 await expect(page.locator('#request-context')).toContainText('Submitted: partial fixture');
 state='failed';await submit.click();await expect(status).toHaveAttribute('data-ui-state','error');
 await expect(page.locator('#request-context')).toContainText('Submitted: edited but not submitted');
 await page.screenshot({path:info.outputPath('r2-06-failed.png'),fullPage:false});
 state='complete';await submit.click();await expect(status).toHaveAttribute('data-ui-state','ready');
 await expect(status).toContainText('No matches in this bounded response');
});


test('native concept journey without diagram or implicit query changes [assistive-text-route-r3]',async({page},info)=>{
 await page.setViewportSize({width:390,height:844});await page.goto('/#all-tools',{waitUntil:'domcontentloaded'});
 await expect(page.locator('#concept-list button')).toHaveCount(2);
 await expect(page.locator('#concept-visual')).not.toHaveAttribute('open','');
 await expect(page.locator('#observed-visual')).not.toHaveAttribute('open','');
 await expect(page.locator('#concept-graph')).toBeHidden();
 const outbound=[];page.on('request',req=>{if(req.method()==='POST')outbound.push(new URL(req.url()).pathname)});
 await page.locator('#query').fill('keep this query');
 await page.locator('#advanced-settings > summary').click();
 await page.locator('#terms').fill('keep these terms');
 await page.locator('#web').check();
 const filter=page.locator('#concept-filter');await filter.fill('edition');
 await expect(page.locator('#query')).toHaveValue('keep this query');
 await expect(page.locator('#terms')).toHaveValue('keep these terms');
 const button=page.getByRole('button',{name:'Edition',exact:true});await button.focus();await page.keyboard.press('Enter');
 await expect(button).toBeFocused();await expect(button).toHaveAttribute('aria-pressed','true');
 await expect(page.locator('#concept-relations')).toContainText('Edition');
 await expect(page.locator('#concept-relations')).toContainText('subclass_of');
 await expect(page.locator('#query')).toHaveValue('keep this query');
 await expect(page.locator('#terms')).toHaveValue('keep these terms');
 await expect(page.locator('#web')).toBeChecked();
 await page.locator('#concept-prepare').scrollIntoViewIfNeeded();
 const ax=await page.locator('#concepts').ariaSnapshot();
 expect(ax).toContain('button "Edition" [pressed]');
 expect(ax).toContain('Prepare search from selected concept');
 expect(ax).not.toContain('Scrollable provisional concept diagram');
 await info.attach('r3-concept-aria-tree',{body:ax,contentType:'text/plain'});
 await page.locator('#concepts').screenshot({path:info.outputPath('r3-text-concept.png')});
 await page.locator('#concept-prepare').focus();await page.keyboard.press('Enter');
 await expect(page.locator('#query')).toBeFocused();await expect(page.locator('#query')).toHaveValue('Edition');
 await expect(page.locator('#web')).not.toBeChecked();
 expect(outbound).toEqual([]);
 await filter.fill('not-in-fixture');await expect(page.locator('#concept-filter-status')).toContainText('No matching');
 await expect(page.locator('#concept-detail')).toContainText('Edition');
 await filter.fill('');await page.locator('#concept-list button').filter({hasText:'Creative work'}).click();
 await expect(page.locator('#concept-lexemes [lang="de"]')).toHaveText('kreatives Werk');
 await expect(page.locator('#concept-lexemes [lang="th"]')).toHaveText('งานสร้างสรรค์');
 await expect(page.locator('#query')).toHaveValue('Edition');
 await page.locator('#submit').click();await expect(page.locator('#status')).toContainText('Unique observed: 2');
 await expect(page.locator('#observed-list button')).toHaveCount(2);
 await expect(page.locator('#observed-graph')).toBeHidden();
 await page.locator('#observed-list button').last().click();await expect(page.locator('#observed-selection')).toContainText('Selected evidence: Edition');
 await expect(page.locator('#observed-items')).toContainText('Assessment eligibility: NO');
 await page.locator('#observations').screenshot({path:info.outputPath('r3-text-observed.png')});
 const a=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22a','wcag22aa']).analyze();
 expect(a.violations,a.violations.map(v=>v.id).join(',')).toEqual([]);
 await reflow(page,'text route narrow');
 await page.emulateMedia({forcedColors:'active',reducedMotion:'reduce'});
 await page.locator('#concept-list button').first().focus();
 await page.locator('#concepts').screenshot({path:info.outputPath('r3-text-forced-colors.png')});
});


test('R5 primary result announcement is independent of graph latency and background resets [sonic-feedback-r5]',async({page},info)=>{
 await page.goto('/#all-tools',{waitUntil:'domcontentloaded'});
 await expect(page.locator('#submit')).toHaveText('Run read-only search');
 let releaseGraph;const held=new Promise(resolve=>releaseGraph=resolve);
 let seen=false;
 await page.route('**/api/v1/query/observed-graph',async route=>{
  seen=true;await held;
  await route.fulfill({json:{status:'lexical_candidates_observed',concepts:[{id:'public:edition',label:'Edition',distinct_returned_torrents:1}],evidence_edges:[]}});
 });
 await page.evaluate(()=>{
  window.announcements=[];
  for(const id of ['query-announcement','panel-announcement']){
   const node=document.getElementById(id);
   new MutationObserver(()=>{if(node.textContent)window.announcements.push({id,text:node.textContent});}).observe(node,{childList:true,subtree:true,characterData:true});
  }
 });
 try{
  await page.locator('#query').fill('creative work');
  await page.locator('#submit').click();
  await expect(page.locator('#status')).toContainText('Unique observed: 2');
  await expect(page.locator('#query-announcement')).toHaveText('Search complete. 2 records found in this bounded response.');
  await expect(page.locator('#submit')).toBeEnabled();
  await expect.poll(()=>seen).toBe(true);
  await expect(page.locator('#observed-list button')).toHaveCount(0);
  await expect(page.locator('#results-heading')).toBeFocused();
  await expect(page.locator('#panel-announcement')).toBeEmpty();
  await page.screenshot({path:info.outputPath('r5-results-before-graph.png'),fullPage:false});
  releaseGraph();
  await expect(page.locator('#observed-list button')).toHaveCount(1);
  await expect(page.locator('#panel-announcement')).toBeEmpty();
  await page.locator('#observed-list button').click();
  await expect(page.locator('#panel-announcement')).toContainText('Selected evidence: Edition');
  const log=await page.evaluate(()=>window.announcements);
  expect(log.filter(x=>x.id==='query-announcement'&&x.text.startsWith('Search complete.'))).toHaveLength(1);
  expect(log.filter(x=>x.id==='panel-announcement')).toHaveLength(1);
  await info.attach('announcement-dom-receipt',{body:JSON.stringify(log,null,2),contentType:'application/json'});
  await page.route('**/api/v1/query/execute',route=>route.fulfill({json:{state:'partial',results:[],track_counts:{direct:0,concept:0},failures:[],warnings:[]}}));
  await page.locator('#submit').click();await expect(page.locator('#query-announcement')).toHaveText('Search incomplete. 0 records returned. Absence not established.');
  await expect(page.locator('#status')).toHaveAttribute('data-ui-state','blocked');
  await expect(page.locator('#panel-announcement')).toBeEmpty();
  const a=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22a','wcag22aa']).analyze();
  expect(a.violations,a.violations.map(v=>v.id).join(',')).toEqual([]);
 }finally{releaseGraph();}
});


test('R6 visually discoverable task workspaces and exact evidence on demand [discoverable-workspaces-r6]',async({page},info)=>{
 await page.goto('/',{waitUntil:'domcontentloaded'});
 await expect(page.locator('#submit')).toHaveText('Run read-only search');
 await expect(page.locator('html')).toHaveAttribute('data-workspace','search');
 await expect(page.locator('.primary-nav a[href="#search"]')).toHaveAttribute('aria-current','page');
 for(const id of ['concepts','observations','facets','sweep','technical-evidence'])await expect(page.locator('#'+id)).toBeHidden();
 const post=[];page.on('request',req=>{if(req.method()==='POST')post.push(new URL(req.url()).pathname)});
 await page.locator('#query').fill('creative work');
 await page.screenshot({path:info.outputPath('r6-search.png'),fullPage:false});
 await page.locator('#submit').click();
 await expect(page.locator('#status')).toContainText('Unique observed: 2');
 await expect(page.locator('#direct article strong').first()).toBeInViewport();
 const detail=page.locator('#direct .record-details').first();
 await expect(detail).not.toHaveAttribute('open','');
 await expect(detail.locator('.hash-row')).toBeHidden();
 await page.screenshot({path:info.outputPath('r6-results.png'),fullPage:false});
 await detail.locator('summary').click();
 await expect(detail.locator('.hash-row code')).toBeVisible();
 await expect(detail.locator('.match-reason')).toContainText('Matched query terms');
 await detail.locator('summary').click();
 await expect(page.locator('#observed-list button')).toHaveCount(2);
 const before=post.slice();
 await page.locator('.primary-nav a[href="#concepts"]').click();
 await expect(page.locator('html')).toHaveAttribute('data-workspace','explore');
 await expect(page.locator('#search')).toBeHidden();await expect(page.locator('#results')).toBeHidden();
 await expect(page.locator('#concepts')).toBeVisible();
 await expect(page.locator('#concept-list button').first()).toBeVisible();
 await expect(page.locator('.primary-nav a[href="#concepts"]')).toHaveAttribute('aria-current','page');
 await expect(page.locator('#concept-heading')).toBeFocused();
 await expect(page.locator('#concept-relations .relation-pivot').first()).toBeInViewport();
 await page.screenshot({path:info.outputPath('r6-explore.png'),fullPage:false});
 await page.locator('#concept-relations .relation-pivot').first().click();
 await expect(page.locator('#concept-detail')).toContainText('Edition');
 await expect(page.locator('#query')).toHaveValue('creative work');
 await page.locator('.primary-nav a[href="#observations"]').click();
 await expect(page.locator('#observations')).toBeVisible();await expect(page.locator('#concepts')).toBeHidden();
 await expect(page.locator('#observed-list button')).toHaveCount(2);
 await page.locator('.primary-nav a[href="#sweep"]').click();
 await expect(page.locator('#research-query')).toContainText('creative work');
 await expect(page.locator('#observations')).toBeHidden();
 await page.locator('.primary-nav a[href="#technical-evidence"]').click();
 await expect(page.locator('#technical-evidence')).toBeVisible();await expect(page.locator('#sweep')).toBeHidden();
 await expect(page.locator('#details')).toContainText('track_counts');
 await page.goBack();await expect(page.locator('#sweep')).toBeVisible();
 await page.locator('.primary-nav a[href="#results"]').click();
 await expect(page.locator('#direct article')).toHaveCount(1);await expect(page.locator('#query')).toHaveValue('creative work');
 expect(post).toEqual(before);
 await page.locator('#all-tools').click();
 await expect(page.locator('html')).toHaveAttribute('data-workspace','all');
 await expect(page.locator('#sweep')).toBeVisible();
 await page.locator('.primary-nav a[href="#concepts"]').click();
 await page.locator('#concept-prepare').click();
 await expect(page.locator('html')).toHaveAttribute('data-workspace','search');await expect(page.locator('#query')).toBeFocused();
 expect(post).toEqual(before);
 await page.setViewportSize({width:320,height:700});
 await reflow(page,'R6 default at 320px');
 const a=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22a','wcag22aa']).analyze();
 expect(a.violations,a.violations.map(v=>v.id).join(',')).toEqual([]);
});

test('CQE composition preserves source search forms and distinct receipt outcomes [cqe-ux-receipt-composition]',async({page},info)=>{
 await page.route('**/api/v1/concepts',route=>route.fulfill({json:{
  schema_version:'bce-graph-preview-v1',snapshot_id:'synthetic-cqe-ux',digest:'a'.repeat(64),authority_status:'pinned-preview-not-normative',
  concepts:[{id:'public:synthetic',label:"Editor's work",search_form:'Editor s work',definition:'Synthetic display-only label',
   lexicalizations:[{language:'fr',term:"l'œuvre",search_form:'l œuvre'}],relations:[]}]
 }}));
 await page.goto('/#all-tools',{waitUntil:'domcontentloaded'});
 await expect(page.locator('#submit')).toHaveText('Run read-only search');
 const posts=[];page.on('request',req=>{if(req.method()==='POST')posts.push(new URL(req.url()).pathname)});
 await page.locator('#query').fill('keep pending');
 await page.locator('#advanced-settings > summary').click();
 await expect(page.locator('#advanced-settings')).toHaveAttribute('open','');
 await page.locator('#web').check();
 await page.locator('#concept-list button').first().click();
 await expect(page.locator('#query')).toHaveValue('keep pending');
 await expect(page.locator('#concept-detail')).toContainText("Editor's work");
 await expect(page.locator('#concept-lexemes')).toContainText("l'œuvre");
 await page.locator('#concept-prepare').click();
 await expect(page.locator('#query')).toHaveValue('Editor s work');
 await expect(page.locator('#terms')).toHaveValue('l œuvre');
 await expect(page.locator('#web')).not.toBeChecked();
 expect(posts).toEqual([]);

 const receipt={version:'sweep-execution-coverage-v1',planned_queries:5,accepted_queries:4,empty_queries:1,capped_queries:0,
  failed_queries:1,not_started_queries:0,not_reached_queries:0,unknown_queries:0,
  queries:[
   {source:'bitmagnet',query_index:0,status:'accepted',returned:0,result_state:'empty',response_records:0,rejected_records:0,has_next_page:false},
   {source:'bitmagnet',query_index:1,status:'accepted',returned:0,result_state:'filtered',response_records:2,rejected_records:2,has_next_page:false},
   {source:'bitmagnet',query_index:2,status:'accepted',returned:0,result_state:'pagination_unknown',response_records:0,rejected_records:0},
   {source:'bitmagnet',query_index:3,status:'failed'},
   {source:'bitmagnet',query_index:4,status:'accepted',returned:0,result_state:'filtered',response_records:2,rejected_records:2}
  ],files:{state:'unavailable'}};
 await page.route('**/api/v1/sweeps/execute',route=>route.fulfill({json:{
  state:'partial',plan:{bitmagnet_queries:[{term:'confirmed empty'},{term:'invalid rows'},{term:'pagination missing'},{term:'failed query'},{term:'filtered and unknown'}],searxng_queries:[]},
  bitmagnet:{results:[]},execution_coverage:receipt,
  file_inspection:{state:'partial',omitted_torrents:0,torrents:[],capture_summary:{state:'partial',inspected_torrents:2,omitted_torrents:1}}
 }}));
 await page.locator('#sweep-run').click();
 const status=page.locator('#sweep-status');
 await expect(status).toContainText('Sweep state: partial');
 await expect(status).toHaveAttribute('data-ui-state','blocked');
 await expect(status).toContainText('1 with zero rows');
 await expect(page.locator('#panel-announcement')).toHaveText(await status.textContent());
 const outcomes=page.getByRole('list',{name:'Sweep query outcomes'});
 await expect(outcomes.getByRole('listitem')).toHaveCount(5);
 await expect(outcomes).toContainText('confirmed empty · Zero rows');
 await expect(outcomes).toContainText('invalid rows · 0 eligible rows (filtered records) · 2 rejected of 2 response records');
 await expect(outcomes).toContainText('pagination missing · 0 eligible rows (pagination unknown)');
 await expect(outcomes).toContainText('failed query · Query failed');
 await expect(outcomes).toContainText('filtered and unknown · 0 eligible rows (filtered records; pagination unknown) · 2 rejected of 2 response records');
 await expect(page.locator('#sweep-file-evidence')).toContainText('Original capture: 2 inspected · 1 omitted · partial');
 await expect(page.locator('#sweep-file-evidence')).toContainText('File inspection: unavailable');
 expect(posts).toEqual(['/api/v1/sweeps/execute']);
 await page.locator('#sweep-file-evidence').screenshot({path:info.outputPath('cqe-receipt-composition.png')});
 const ax=await outcomes.ariaSnapshot();
 await info.attach('cqe-sweep-outcomes-aria',{body:ax,contentType:'text/plain'});
 await reflow(page,'CQE composed receipt');
});

test('ordinary search separates local capture limits from external observations [cqe-ordinary-coverage]',async({page},info)=>{
 await page.route('**/api/v1/query/execute',route=>route.fulfill({json:{
  state:'complete',results:[],external_results:[{title:'Synthetic external observation',url:'https://example.invalid/evidence',engines:['synthetic']}],
  track_counts:{direct:0,concept:0},failures:[],warnings:[],before_filters:0,after_filters:0,
  coverage:[{track:'direct',term:'synthetic',returned:0,response_records:2,rejected_records:2,has_next_page:null}]
 }}));
 await page.goto('/#all-tools',{waitUntil:'domcontentloaded'});
 await expect(page.locator('#submit')).toHaveText('Run read-only search');
 await page.locator('#query').fill('synthetic coverage');
 await page.locator('#advanced-settings > summary').click();
 await expect(page.locator('#advanced-settings')).toHaveAttribute('open','');
 await page.locator('#web').check();
 await page.locator('#submit').click();
 const status=page.locator('#status');
 await expect(status).toContainText('Unique observed: 0 (local)');
 await expect(status).toContainText('External observations: 1');
 await expect(status).toContainText('External upstream coverage not established');
 await expect(status).toContainText('No eligible local records in this bounded view');
 await expect(status).toContainText('2 native response rows rejected');
 await expect(status).toContainText('1 native query has unknown pagination');
 await expect(status).not.toContainText('No matches in this bounded response');
 await expect(page.locator('#query-announcement')).toHaveText('Search complete. 0 local records; 1 external observation. 2 native response rows rejected; 1 native query has unknown pagination. External upstream coverage not established. Absence not established.');
 await expect(page.locator('#external')).toContainText('Synthetic external observation');
 await expect(page.locator('#status')).toHaveAttribute('data-ui-state','ready');
 await info.attach('ordinary-query-announcement',{body:await page.locator('#query-announcement').textContent(),contentType:'text/plain'});
 await reflow(page,'ordinary mixed coverage');
});

test('sparse observed map fits actual narrow viewport; dense map retains scroll and text route [observed-map-internal-geometry]',async({page},info)=>{
 await page.setViewportSize({width:320,height:700});
 await open(page);
 const graph=page.locator('#observed-graph');
 const region=page.getByRole('region',{name:'Scrollable observed evidence diagram'});
 const query=page.locator('#query');
 await query.fill('creative work');
 await page.locator('#submit').click();
 await expect(page.locator('#observed-list button')).toHaveCount(2);
 await expect(graph).toHaveAttribute('data-sparse','true');
 await expect(graph).toHaveAttribute('viewBox','250 0 200 340');
 const sparse=await region.evaluate(el=>{
  const bounds=el.getBoundingClientRect();
  const shapes=[...el.querySelectorAll('.graph-node-shape,.graph-node-label,.graph-center,.graph-center-label')].map(node=>{
   const r=node.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height};
  });
  return {width:el.clientWidth,scroll:el.scrollWidth,shapes,bounds:{left:bounds.left,right:bounds.right,top:bounds.top,bottom:bounds.bottom}};
 });
 expect(sparse.scroll).toBeLessThanOrEqual(sparse.width+1);
 expect(sparse.shapes).toHaveLength(6);
 for(const shape of sparse.shapes){
  expect(shape.width).toBeGreaterThan(0);
  expect(shape.height).toBeGreaterThan(0);
  expect(shape.left).toBeGreaterThanOrEqual(sparse.bounds.left-1);
  expect(shape.right).toBeLessThanOrEqual(sparse.bounds.right+1);
  expect(shape.top).toBeGreaterThanOrEqual(sparse.bounds.top-1);
  expect(shape.bottom).toBeLessThanOrEqual(sparse.bounds.bottom+1);
 }
 await region.screenshot({path:info.outputPath('observed-map-sparse-320.png')});
 await info.attach('observed-sparse-geometry',{body:JSON.stringify(sparse,null,2),contentType:'application/json'});
 const denseNodes=Array.from({length:6},(_,index)=>({id:'synthetic-'+index,label:'Synthetic '+index,distinct_returned_torrents:1}));
 await page.route('**/api/v1/query/observed-graph',route=>route.fulfill({json:{status:'lexical_candidates_observed',concepts:denseNodes,evidence_edges:[]}}));
 await page.locator('#submit').click();
 await expect(page.locator('#observed-list button')).toHaveCount(6);
 await expect(graph).toHaveAttribute('data-sparse','false');
 await expect(graph).toHaveAttribute('viewBox','0 0 700 340');
 const dense=await region.evaluate(el=>({width:el.clientWidth,scroll:el.scrollWidth}));
 expect(dense.scroll).toBeGreaterThan(dense.width);
 await page.locator('#observed-list button').last().click();
 await expect(page.locator('#observed-list button').last()).toHaveAttribute('aria-pressed','true');
 await reflow(page,'dense observed graph at 320 CSS px');
});
