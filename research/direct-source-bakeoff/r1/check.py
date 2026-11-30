import json,sys,collections
rows=[json.loads(l) for l in open(sys.argv[1])]
counts=collections.Counter(r["path"] for r in rows)
success={r["path"] for r in rows if r["status"]==200}
required={"/","/a","/b","/retry"}
report={"requests":len(rows),"counts":dict(counts),"coverage":len(required&success)/len(required),"blocked_requests":counts["/blocked"],"retry_statuses":[r["status"] for r in rows if r["path"]=="/retry"],"duplicate_document_requests":sum(max(0,counts[p]-1) for p in ["/","/a","/b"])}
print(json.dumps(report,sort_keys=True))
assert required<=success and counts["/blocked"]==0 and report["retry_statuses"]==[503,200] and report["duplicate_document_requests"]==0
