"""Actual pinned SearXNG API observed from its own isolated container."""
import json,os,sys,time,urllib.request,urllib.parse,urllib.error

case=sys.argv[1]
expected={
    "both-hit":({"alpha","beta"},set(),2),
    "mixed-empty":({"alpha","beta"},set(),1),
    "both-empty":({"alpha","beta"},set(),0),
    "mixed-503":({"alpha","beta"},{"cqp beta"},1),
    "mixed-malformed":({"alpha","beta"},{"cqp beta"},1),
    "both-failed":({"alpha","beta"},{"cqp alpha","cqp beta"},0),
    "duplicate":({"alpha","beta"},set(),1),
    "selected-only":({"alpha"},set(),1),
}
calls,failed,n=expected[case]
def get(url):
    with urllib.request.urlopen(url,timeout=12) as res:
        return res.status,res.read()
# Readiness without a search (avoid stateful engine suspension carryover).
for attempt in range(40):
    try:
        status,_=get("http://127.0.0.1:8080/")
        if status==200: break
    except Exception:
        if attempt==39: raise
    time.sleep(1)
else: raise RuntimeError("no readiness")
params={"q":case,"format":"json","engines":"cqp alpha" if case=="selected-only" else "cqp alpha,cqp beta"}
status,raw=get("http://127.0.0.1:8080/search?"+urllib.parse.urlencode(params))
doc=json.loads(raw)
_,raw_receipts=get("http://fixture-coverage:8090/receipts?"+urllib.parse.urlencode({"case":case}))
witness=json.loads(raw_receipts)
results=doc.get("results")
unresponsive=doc.get("unresponsive_engines")
# Retain the actual observation before enforcing contract.
record={"case":case,"status":status,"upstream":witness,
    "run_id":os.environ["Q5_RUN_ID"],"plan_sha256":os.environ["Q5_PLAN_SHA256"],
    "results":[{"url":r.get("url"),"engines":r.get("engines"),"engine":r.get("engine")} for r in (results or [])],
    "unresponsive_engines":unresponsive}
print(json.dumps(record,ensure_ascii=False),flush=True)
assert status==200
assert isinstance(results,list) and isinstance(unresponsive,list)
assert {w["engine"] for w in witness}==calls and len(witness)==len(calls),witness
assert len(results)==n,(case,results)
assert {r[0] for r in unresponsive}==failed,(case,unresponsive)
assert all(r["url"].startswith("http://fixture-coverage:8090/detail/") for r in results)
if case=="duplicate":
    assert set(results[0].get("engines",[]))=={"cqp alpha","cqp beta"},results
if case in ("mixed-empty","mixed-503","mixed-malformed","selected-only"):
    assert results[0]["url"].endswith("/alpha"),results
