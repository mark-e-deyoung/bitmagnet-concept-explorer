// R25 generated-only browser-side seam checks; no swarm or credential traffic.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const page=fs.readFileSync('web/index.html','utf8');
const main=fs.readFileSync('main.go','utf8');
function slice(start,end){
 const a=page.indexOf(start),b=page.indexOf(end,a+start.length);
 assert.ok(a>=0&&b>a, 'expected exact UI seam: '+start);
 return page.slice(a,b);
}
class Element {
 constructor(tag){this.tagName=tag;this.children=[];this.attrs={};this.textContent='';this.dataset={};}
 append(...nodes){this.children.push(...nodes)}
 replaceChildren(...nodes){this.children=[...nodes]}
 setAttribute(k,v){this.attrs[k]=v}
 addEventListener() {}
}
function node(tag){return new Element(tag)}
function find(root,tag){return root.children.flatMap(n=>[(n.tagName===tag?n:null),...find(n,tag)].filter(Boolean))}
function renderer(target){
 const regions={direct:node('div')};
 const context={document:{createElement:node},navigator:{},inspectionTarget:target,root:regions.direct};
 vm.createContext(context);
 vm.runInContext('const $=id=>root; let inspectionTarget='+JSON.stringify(target)+';\n'+
  slice('function displayItems(', 'function clearQueryEvidence('),context);
 return {render:rows=>vm.runInContext('displayItems("direct",rows)',{...context,rows}),regions,context};
}
function runRows(target,hash){
 const root=node('div');
 const context={root,document:{createElement:node},navigator:{},rows:[{title:'Generated fixture',info_hash:hash,tracks:['direct']}]};
 vm.createContext(context);
 vm.runInContext('const $=id=>root;let inspectionTarget='+JSON.stringify(target)+';\n'+
   slice('function displayItems(', 'function clearQueryEvidence(')+'\ndisplayItems("direct",rows)',context);
 return find(root,'a');
}
const good='0123456789abcdef0123456789abcdef01234567';
test('matching admitted target receives only an inert prepare link',()=>{
 const links=runRows(good,good.toUpperCase());
 assert.equal(links.length,1);
 assert.equal(links[0].href,'/inspect');
 assert.match(links[0].textContent,/no payload/i);
});
test('unknown, unadmitted and malformed hashes do not receive a link',()=>{
 for(const [target,hash] of [['',good],[good,'f'.repeat(40)],[good,'not-a-hash'],['x',good]]){
  assert.equal(runRows(target,hash).length,0,target+' '+hash);
 }
});
test('bounded capability probe is read only and refuses false authority',async()=>{
 const requests=[];
 const context={response:{ok:true,json:async()=>({enabled:true,authority:'single_operator_fixture',target:good,epoch:1})},requests};
 context.fetch=async (path,options)=>{requests.push({path,options});return context.response};
 vm.createContext(context);
 vm.runInContext('let inspectionTarget="";\n'+slice('async function loadInspectionTarget()', 'async function capabilities(')+
 '\nfunction target(){return inspectionTarget}',context);
 await vm.runInContext('loadInspectionTarget()',context);
 assert.equal(vm.runInContext('target()',context),good);
 assert.deepEqual(requests.map(x=>x.path),['/api/v1/inspection/capabilities']);
 assert.equal(requests[0].options.cache,'no-store');
 assert.equal(requests[0].options.method,undefined);
 for(const body of [
  {enabled:true,authority:'other',target:good,epoch:1},
  {enabled:true,authority:'single_operator_fixture',target:'invalid',epoch:1},
  {enabled:false,authority:'single_operator_fixture',target:good,epoch:1},
  {enabled:true,authority:'single_operator_fixture',target:good,epoch:0},
 ]){
  context.response={ok:true,json:async()=>body};
  await vm.runInContext('loadInspectionTarget()',context);
  assert.equal(vm.runInContext('target()',context),'');
 }
});
test('server exposes only enablement, not privileged target, on public capability route',()=>{
 assert.match(main,/"btse_inspection_available": inspectionEnabled/);
 assert.match(page,/if\(r\.ok && c\.btse_inspection_available===true\) await loadInspectionTarget\(\)/);
 assert.ok(!page.includes('fetch("/api/v1/inspection/manifest'));
});
