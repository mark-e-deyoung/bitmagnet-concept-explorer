// R26 generated-only shortlist DOM contract and selection guard.
// No network, provider, credentials, or acquisition operations.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const page=fs.readFileSync('web/index.html','utf8');
const start=page.indexOf("let shortlistItems=new Map(),shortlistQuery='';");
const stop=page.indexOf('function displayItems(',start);
assert.ok(start>0&&stop>start,'missing complete shortlist implementation');
const source=page.slice(start,stop);
class Element {
 constructor(tag='div'){this.tag=tag;this.children=[];this.textContent='';this.disabled=false;this.attrs={};this.handlers={};this.dataset={}}
 replaceChildren(...kids){this.children=[...kids]}
 append(...kids){this.children.push(...kids)}
 setAttribute(name,value){this.attrs[name]=value}
 addEventListener(name,fn){this.handlers[name]=fn}
}
function fixture(){
 const ids=new Map(['shortlist-selected','shortlist-json','shortlist-status','shortlist-clear','shortlist-copy'].map(x=>[x,new Element()]));
 const document={createElement:tag=>new Element(tag),querySelectorAll:()=>[]};
 const context={document, ids, fetch:()=>{throw Error('shortlist must never contact network')}};
 vm.createContext(context);
 vm.runInContext('const $=id=>ids.get(id);\n'+source+'\nfunction R26proposal(){return shortlistDraft()}\nfunction R26add(hash,title){return shortlistAdd(hash,title)}',context);
 const add=(hash,title)=>vm.runInContext('R26add('+JSON.stringify(hash)+','+JSON.stringify(title)+')',context);
 const proposal=()=>JSON.parse(JSON.stringify(vm.runInContext('R26proposal()',context)));
 return {ids,add,proposal};
}
const hash=i=>i.toString(16).padStart(40,'0');
test('selection proposal is inert and explicitly non-authoritative',()=>{
 const f=fixture();assert.equal(f.add(hash(1),'Generated fixture'),true);
 const out=f.proposal();
 assert.equal(out.schema,'btse-shortlist-preview-v0');
 assert.equal(out.authority,'ADVISORY_ONLY');
 assert.equal(out.provenance,'BCE_READ_ONLY_RESULT');
 assert.equal(out.implicit_acquisition,false);
 assert.equal(out.acquired_bytes,0);
 assert.equal(out.review_required,true);
 assert.equal(out.candidates.length,1);
 assert.equal(out.candidates[0].evidence,'CACHED_TITLE_AND_INFOHASH_UNVERIFIED');
});
test('8 item bounded shortlist, duplicate toggling, invalid hash refusal',()=>{
 const f=fixture();
 for(let i=1;i<=8;i++)assert.equal(f.add(hash(i),'generated '+i),true);
 assert.equal(f.proposal().candidates.length,8);
 assert.equal(f.add(hash(9),'overflow'),false);
 assert.equal(f.proposal().candidates.length,8);
 assert.equal(f.add(hash(2),'remove'),true);
 assert.equal(f.proposal().candidates.length,7);
 assert.equal(f.add('not-a-hash','invalid'),false);
 assert.equal(f.add(hash(9).toUpperCase(),'new'),true);
 assert.equal(f.proposal().candidates.length,8);
 assert.equal(new Set(f.proposal().candidates.map(x=>x.info_hash)).size,8);
});
test('untrusted titles render as inert text and proposals are bounded',()=>{
 const f=fixture();assert.equal(f.add(hash(3),'<img src=x onerror=alert(1)>'.repeat(30)),true);
 const x=f.proposal().candidates[0];
 assert.ok(x.title.length<=160);
 assert.ok(x.title.startsWith('<img'));
 const li=f.ids.get('shortlist-selected').children[0];
 assert.match(li.textContent,/^<img/);
 assert.equal(li.children[0].tag,'button');
 assert.equal(typeof li.children[0].handlers.click,'function');
 assert.equal(f.ids.get('shortlist-clear').disabled,false);
});
test('new search clears volatile shortlist rather than silently carrying authority',()=>{
 assert.match(page,/clearQueryEvidence\('Current query in progress; previous evidence cleared\.'\);shortlistItems\.clear\(\);shortlistQuery='';renderShortlist\(\);/);
 assert.match(page,/shortlistQuery=body\.query;/);
 assert.match(page,/choose\.addEventListener\('click',\(\)=>\{shortlistAdd\(hash,x\.title/);
 assert.equal((page.match(/id="shortlist"/g)||[]).length,1);
 assert.equal((page.match(/id="shortlist-json"/g)||[]).length,1);
 assert.equal(source.includes('fetch('),false);
 assert.equal(source.includes('Acquire('),false);
});
