import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const html = readFileSync(new URL('./index.html', import.meta.url), 'utf8');
const extract = (startMarker, endMarker) => {
  const start = html.indexOf(startMarker);
  const end = html.indexOf(endMarker, start);
  assert.ok(start >= 0 && end > start, `production source exists: ${startMarker}`);
  return html.slice(start, end);
};
const clearHelper = extract('function clearQueryEvidence(', '\nasync function capabilities()');
const clearIDs = [
  'status', 'direct', 'concept', 'overlap', 'external', 'details',
  'observed-graph', 'observed-list', 'observed-items', 'observed-selection', 'observed-status',
  'native-facet-data', 'native-facet-status', 'sweep-details', 'sweep-status', 'sweep-file-evidence',
];
const makeElements = () => new Map([...clearIDs, 'panel-announcement', 'minseeders', 'minleechers', 'adult', 'sweep-run', 'sweep-plan', 'sweep-limits', 'languages', 'media', 'query'].map(id => [id, {
  textContent: 'stale evidence from previous query', children: [], value: '', disabled: false,
  listeners: {}, replaceChildren() { this.children = []; },
  addEventListener(name, listener) { this.listeners[name] = listener; },
}]));

for (const scenario of ['new request', 'timeout', 'HTTP 422', 'HTTP 401']) {
  const elements = makeElements();
  const context = { $: id => elements.get(id) };
  const generations = vm.runInNewContext(`let observedToken=0,facetToken=0,sweepToken=0,limitsToken=0,sweepDisplayToken=0; ${clearHelper}; clearQueryEvidence(${JSON.stringify(scenario)}); [observedToken,facetToken,sweepToken,limitsToken,sweepDisplayToken]`, context);
  assert.deepEqual(Array.from(generations), [1, 1, 1, 1, 1]);
  assert.equal(elements.get('panel-announcement').textContent,'','clear does not announce stale evidence');
  for (const id of clearIDs.filter(id => id !== 'status')) {
    assert.equal(elements.get(id).textContent, scenario, `${scenario} clears ${id}`);
    assert.deepEqual(elements.get(id).children, [], `${scenario} removes nodes from ${id}`);
  }
}

function deferred() {
  let resolve;
  const promise = new Promise(r => { resolve = r; });
  return { promise, resolve };
}

async function proveLateResponseCannotRestore(widget, start, end, setup) {
  const fn = extract(start, end);
  const elements = makeElements();
  const pending = deferred();
  let fetchCalls = 0;
  elements.get('adult').value = 'any';
  const context = {
    $: id => elements.get(id),
    fetch: () => { fetchCalls++; return pending.promise; },
    AbortController,
    setTimeout,
    clearTimeout,
    buildSweepRequest: () => ({ query: 'synthetic', include_searxng: false, external_consent: false }),
  };
  const invoke = vm.runInNewContext(`${setup}
    let observedToken=0,facetToken=0,sweepToken=0,limitsToken=0,sweepDisplayToken=0,canExecute=true; function renderSweepFiles(){}
    ${clearHelper}
    ${fn}
    ${widget === 'native facets' ? 'loadNativeFacets()' : 'sweepAction(false)'}`, context);
  elements.get('minseeders').value = '';
  elements.get('minleechers').value = '';
  // Start the request before clearing, then let its successful response arrive.
  await Promise.resolve();
  assert.equal(fetchCalls, 1, `${widget} test must start a real deferred request`);
  vm.runInNewContext("clearQueryEvidence('new query')", context);
  pending.resolve({ ok: true, status: 200, json: async () => ({
    total_count: 9, total_count_is_estimate: false, groups: {},
    state: 'complete', bitmagnet_queries: [], searxng_queries: [],
  }) });
  await invoke;
  const target = widget === 'native facets' ? 'native-facet-status' : 'sweep-status';
  assert.equal(elements.get(target).textContent, 'new query', `${widget} response arriving late must stay cleared`);
}

await proveLateResponseCannotRestore(
  'native facets', 'async function loadNativeFacets()', "\n$('native-facet-button').addEventListener", '',
);
await proveLateResponseCannotRestore(
  'sweep', 'async function sweepAction(execute)', "\n$('sweep-plan').addEventListener", '',
);
const limitsHandler = extract("$('sweep-limits').addEventListener('click',async()=>{", '\n});\n\n');
{
  const elements = makeElements();
  const pending = deferred();
  const context = { $: id => elements.get(id), fetch: () => pending.promise };
  vm.runInNewContext(`let observedToken=0,facetToken=0,sweepToken=0,limitsToken=0,sweepDisplayToken=0; ${clearHelper}; ${limitsHandler}\n});`, context);
  const invoke = elements.get('sweep-limits').listeners.click();
  vm.runInNewContext("clearQueryEvidence('new query')", context);
  pending.resolve({ ok: true, json: async () => ({ remaining_searxng_json_requests: 1 }) });
  await invoke;
  assert.equal(elements.get('sweep-status').textContent, 'new query', 'late limits response must stay cleared');
}

const sweepFunction = 'function renderSweepFiles(){}\n' + extract('async function sweepAction(execute)', "\n$('sweep-plan').addEventListener");
const limitsResponse = {
  remaining_searxng_json_requests: 2, max_searxng_json_requests_per_hour: 3,
  searxng_cooldown_seconds: 0, sweep_deadline_seconds: 55, client_timeout_seconds: 80,
  max_concurrent_sweeps: 1, searxng_sweep_admitted: true,
};
const sweepResponse = { bitmagnet_queries: [{}], searxng_queries: [], state: 'complete' };
for (const newer of ['limits', 'sweep']) {
  const elements = makeElements();
  const pending = new Map(['/api/v1/sweeps/limits', '/api/v1/sweeps/plan'].map(path => [path, deferred()]));
  const context = {
    $: id => elements.get(id),
    fetch: path => pending.get(path).promise,
    AbortController, setTimeout, clearTimeout,
    buildSweepRequest: () => ({ query: 'synthetic', include_searxng: false, external_consent: false }),
  };
  vm.runInNewContext(`let observedToken=0,facetToken=0,sweepToken=0,limitsToken=0,sweepDisplayToken=0; ${clearHelper}; ${sweepFunction}; ${limitsHandler}\n});`, context);
  const sweepPromise = vm.runInNewContext('sweepAction(false)', context);
  const limitsPromise = elements.get('sweep-limits').listeners.click();
  if (newer === 'limits') {
    pending.get('/api/v1/sweeps/plan').resolve({ ok: true, json: async () => sweepResponse });
    await sweepPromise;
    assert.equal(elements.get('sweep-status').textContent, 'Reading local sweep limits…', 'late sweep must not overwrite newer limits status');
    pending.get('/api/v1/sweeps/limits').resolve({ ok: true, json: async () => limitsResponse });
    await limitsPromise;
    assert.match(elements.get('sweep-status').textContent, /^SearXNG JSON budget:/);
  } else {
    // Start a fresh sweep after limits so the sweep owns the shared display.
    const secondSweep = vm.runInNewContext('sweepAction(false)', context);
    pending.get('/api/v1/sweeps/limits').resolve({ ok: true, json: async () => limitsResponse });
    await limitsPromise;
    assert.match(elements.get('sweep-status').textContent, /^Preparing bounded sweep plan/);
    pending.get('/api/v1/sweeps/plan').resolve({ ok: true, json: async () => sweepResponse });
    await Promise.all([sweepPromise, secondSweep]);
    assert.match(elements.get('sweep-status').textContent, /^Plan ready;/);
  }
}

console.log('PASS: query clears invalidate pending facet, sweep, and limits evidence; late facet/sweep responses cannot restore stale output');

const renderFiles = extract('function renderSweepFiles(inspection, rows, bitmagnet, plan, executionCoverage)', 'async function sweepAction');
{
  const elements = makeElements();
  const context = {
    $: id => elements.get(id),
    document: { createElement: () => ({ textContent: '', append() {} }) },
  };
  const rendered = [];
  const output = elements.get('sweep-file-evidence');
  output.append = element => rendered.push(element.textContent);
  vm.runInNewContext(`${renderFiles}
    renderSweepFiles({ state: 'complete', omitted_torrents: 0,
    format_coverage: { observed_in_sample: 0, observed_with_literal_filename: 0, observed_with_normalized_filename: 0, not_observed_in_sample: 1, unknown: 1 }, torrents: [
      { info_hash: 'empty', state: 'complete', files: [] },
      { info_hash: 'mixed', state: 'complete', expected_format: 'not_observed_in_sample', files: [{ path: 'example.xci' }] },
    ] }, []);
  `, context);
  assert.ok(rendered.includes('Expected file extension in sampled packages: 0 observed · 1 not observed · 1 unknown · 0 with a literal filename match · 0 with a normalized filename match'));
  assert.ok(rendered.includes('The returned package has an empty file list.'));
  assert.ok(rendered.includes('Expected extension not observed in sampled files.'));
}

{
  const compute = extract('function conceptIDsFromInput', 'for(const [button,destination]');
  const fields = new Map([
    ['concept-expansion-ids', {value:''}], ['sweep-include-concepts',{value:''}],
    ['sweep-exclude-concepts',{value:''}], ['concept-descendants',{checked:true}],
    ['use-concept',{checked:false}], ['concept-branch-status',{textContent:''}],
  ]);
  const context = { $: id => fields.get(id) };
  const concepts = [
    {id:'root',relations:[{predicate:'related',target_id:'unrelated'}]},
    {id:'child',relations:[{predicate:'subclass_of',target_id:'root'}]},
    {id:'leaf',relations:[{predicate:'skos:broader',target_id:'child'},{predicate:'narrower',target_id:'root'}]},
    {id:'unrelated',relations:[]},
    ...Array.from({ length: 8 }, (_,i) => ({id:'extra'+i,relations:[]})),
  ];
  context.concepts = concepts;
  const ids = vm.runInNewContext(`
    let conceptCatalog={concepts},focusConcept=concepts[0];
    ${compute};
    const branch=conceptBranchIDs(concepts,'root',true);
    stageConceptBranch('concept-expansion-ids');
    stageConceptBranch('sweep-include-concepts');
    stageConceptBranch('sweep-exclude-concepts');
    [branch, selectedExpansionIDs(), conceptBranchIDs(concepts,'root',false)];
  `, context);
  assert.deepEqual(JSON.parse(JSON.stringify(ids)), [['root','child','leaf'],['root','child','leaf'],['root']]);
  assert.equal(fields.get('sweep-include-concepts').value,'');
  assert.equal(fields.get('sweep-exclude-concepts').value,'root, child, leaf');
  fields.get('concept-expansion-ids').value = Array.from({length:8},(_,i)=>'extra'+i).join(', ');
  vm.runInNewContext("stageConceptBranch('concept-expansion-ids')",context);
  assert.match(fields.get('concept-branch-status').textContent,/exceeds eight/);
  assert.equal(fields.get('concept-expansion-ids').value.split(',').length,8);
}

{
  // Planned full factorial: 2 scopes × 2 sizes × 2 hierarchy directions
  // × 2 cycle conditions × 3 destinations. Every graph has a related-only negative.
  const factors = {
    descendants: [false, true], childCount: [3, 8],
    direction: ['parent-to-child', 'child-to-parent'], cycle: [false, true],
    destination: ['concept-expansion-ids', 'sweep-include-concepts', 'sweep-exclude-concepts'],
  };
  const branchFunctions = extract('function conceptIDsFromInput', 'for(const [button,destination]');
  const buildRequest = extract('function buildSweepRequest()', 'function renderSweepFiles');
  let trials = 0, accepted = 0, budgetRejected = 0;
  for (const descendants of factors.descendants)
  for (const childCount of factors.childCount)
  for (const direction of factors.direction)
  for (const cycle of factors.cycle)
  for (const destination of factors.destination) {
    trials++;
    const fields = new Map([
      ...['concept-expansion-ids','sweep-include-concepts','sweep-exclude-concepts','languages','media',
        'sweep-genre','minseeders','minleechers','sweep-metadata-term','sweep-languages','sweep-local-budget',
        'sweep-external-budget','sweep-metadata-kind','sweep-file-limit','sort','group',
        'sweep-web','sweep-consent','sweep-inspect-files','use-concept'].map(id=>[id,{value:'',checked:false}]),
      ['query',{value:'Synthetic query'}], ['concept-descendants',{checked:descendants}],
      ['concept-branch-status',{textContent:''}],
    ]);
    const graph = [{id:'root',relations:[{predicate:'related',target_id:'related-only'}]}];
    for (let index=1;index<=childCount;index++) {
      const parent=graph.at(-1), child={id:'child'+index,relations:[]};
      if(direction==='parent-to-child')parent.relations.push({predicate:'narrower',target_id:child.id});
      else child.relations.push({predicate:'subclass_of',target_id:parent.id});
      graph.push(child);
    }
    if(cycle)graph.at(-1).relations.push({predicate:'narrower',target_id:'root'});
    graph.push({id:'related-only',relations:[]});
    const result = vm.runInNewContext(`
      let focusConcept=graph[0],conceptCatalog={concepts:graph};
      ${branchFunctions};${buildRequest};
      stageConceptBranch(destination);
      buildSweepRequest();
    `, {$:id=>fields.get(id),graph,destination});
    const selected = descendants?graph.slice(0,-1).map(node=>node.id):['root'];
    if (selected.length > 8) {
      budgetRejected++;
      assert.equal(fields.get(destination).value, '');
      assert.match(fields.get('concept-branch-status').textContent,/exceeds eight/);
      assert.equal(result.concept_ids.length,0);
      assert.equal(result.concept_view,undefined);
    } else {
      accepted++;
      assert.equal(fields.get(destination).value,selected.join(', '));
      const transmitted = destination === 'concept-expansion-ids'?result.concept_ids:
        destination === 'sweep-include-concepts'?result.concept_view.include:result.concept_view.exclude;
      assert.deepEqual(Array.from(transmitted),selected);
    }
  }
  assert.deepEqual({trials,accepted,budgetRejected},{trials:48,accepted:36,budgetRejected:12});
  console.log('BRANCH_FACTORIAL_PASS: 48 trials, 36 accepted, 12 expected budget rejections, zero related-edge leakage');
}

{
  const elements=makeElements();
  const output=elements.get('sweep-file-evidence');
  const rendered=[];
  const lists=[];
  output.append=element=>{rendered.push(element.textContent);if(element.name)lists.push(element);};
  const context={
    $:id=>elements.get(id),
    document:{createElement:()=>({textContent:'',children:[],setAttribute(key,value){if(key==='aria-label')this.name=value;},append(item){this.children.push(item.textContent);}})},
  };
  vm.runInNewContext(`${renderFiles}
    renderSweepFiles({state:'partial',omitted_torrents:0,torrents:[],capture_summary:{state:'partial',inspected_torrents:2,omitted_torrents:1}},
     [],{}, {bitmagnet_queries:[{term:'fixture'},{term:'invalid'},{term:'unknown'},{term:'mixed'}],searxng_queries:[{term:'one'},{term:'two'},{term:'capped'},{term:'empty relay'}]},
     {queries:[{source:'bitmagnet',query_index:0,status:'accepted',returned:0,result_state:'empty'},
      {source:'bitmagnet',query_index:1,status:'accepted',returned:0,result_state:'filtered',response_records:2,rejected_records:2,has_next_page:false},
      {source:'bitmagnet',query_index:2,status:'accepted',returned:0,result_state:'pagination_unknown',response_records:0,rejected_records:0},
      {source:'bitmagnet',query_index:3,status:'accepted',returned:0,result_state:'filtered',response_records:2,rejected_records:2},
      {source:'searxng',query_index:0,status:'failed'},{source:'searxng',query_index:1,status:'not_reached'},
      {source:'searxng',query_index:2,status:'accepted',result_state:'capped',returned:1,response_records:5,rejected_records:1,unexamined_records:3},{source:'searxng',query_index:3,status:'accepted',result_state:'empty',returned:0,upstream_coverage:'unattested'}],
      files:{state:'unavailable'}});
  `,context);
  assert.deepEqual(lists[0].children,['Bitmagnet · fixture · Zero rows','Bitmagnet · invalid · 0 eligible rows (filtered records) · 2 rejected of 2 response records','Bitmagnet · unknown · 0 eligible rows (pagination unknown)','Bitmagnet · mixed · 0 eligible rows (filtered records; pagination unknown) · 2 rejected of 2 response records','SearXNG · one · Query failed','SearXNG · two · Not reached','SearXNG · capped · 1 eligible rows (bounded cap) · 1 rejected of 5 response records · 3 unexamined response records · Upstream coverage not established','SearXNG · empty relay · Zero relay rows · Upstream coverage not established']);
  assert.ok(rendered.includes('Original capture: 2 inspected · 1 omitted · partial; counts below describe the displayed view.'));
  assert.ok(rendered.some(s=>s.startsWith('File inspection: unavailable')));
}
console.log('PASS: sweep receipt view retains failures, not-reached queries and original capture scope');

{
 const outcome=vm.runInNewContext(clearHelper+`
  const limits=nativeCoverageLimitations([{rejected_records:2,has_next_page:null},{rejected_records:1,has_next_page:true},{rejected_records:0,has_next_page:false}],3,1);
  [limits,queryOutcomeAnnouncement('complete',0,2,true,limits),queryOutcomeAnnouncement('partial',0,1,true,[]),queryOutcomeAnnouncement('complete',2)]
 `,{});
 assert.deepEqual(Array.from(outcome[0]),['3 native response rows rejected','1 native query has more pages','1 native query has unknown pagination','Local view filters excluded 2 unique records']);
 assert.equal(outcome[1],'Search complete. 0 local records; 2 external observations. 3 native response rows rejected; 1 native query has more pages; 1 native query has unknown pagination; Local view filters excluded 2 unique records. External upstream coverage not established. Absence not established.');
 assert.equal(outcome[2],'Search incomplete. 0 local records; 1 external observation. External upstream coverage not established. Absence not established.');
 assert.equal(outcome[3],'Search complete. 2 records found in this bounded response.');
}
console.log('PASS: ordinary local/external outcomes and concurrent capture/view limitations remain distinct');
