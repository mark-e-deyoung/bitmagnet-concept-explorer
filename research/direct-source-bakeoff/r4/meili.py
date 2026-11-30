import json,sys,time,urllib.request
base="http://127.0.0.1:17700"
def call(path,data=None,method=None):
    req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data,ensure_ascii=False).encode(),headers={"Content-Type":"application/json","Authorization":"Bearer synthetic-benchmark-key"},method=method)
    with urllib.request.urlopen(req,timeout=10) as res: return json.load(res)
def wait(task):
    end=time.monotonic()+60
    while time.monotonic()<end:
        t=call("/tasks/"+str(task["taskUid"]))
        if t["status"]=="succeeded": return
        if t["status"] in ("failed","canceled"): raise RuntimeError(t)
        time.sleep(.05)
    raise TimeoutError(task)
def search(term):
    return [x["id"] for x in call("/indexes/docs/search",{"q":term,"limit":1000})["hits"]]
if sys.argv[1]=="reopen":
    assert search("replacement sentinel")==["en-001"]
    assert call("/indexes/docs/stats")["numberOfDocuments"]==999
    print("restart_update_delete=PASS")
else:
    docs=json.load(open(sys.argv[1],encoding="utf-8"))
    start=time.monotonic()
    wait(call("/indexes",{"uid":"docs","primaryKey":"id"}))
    wait(call("/indexes/docs/settings",{"searchableAttributes":["body"],"pagination":{"maxTotalHits":1000}},"PATCH"))
    wait(call("/indexes/docs/documents",docs))
    print(json.dumps({"index_setup_and_commit_ms":(time.monotonic()-start)*1000,"documents":len(docs)}))
    for term in ["public domain","gemeinfrei","สาธารณสมบัติ","著作権","公共领域","impossible sentinel"]:
        start=time.monotonic()
        for i in range(15): ids=search(term)
        print(json.dumps({"term":term,"ids":ids,"mean_us":(time.monotonic()-start)*1e6/15},ensure_ascii=False))
    wait(call("/indexes/docs/documents/en-000",method="DELETE"))
    wait(call("/indexes/docs/documents",[{"id":"en-001","body":"replacement sentinel"}]))
