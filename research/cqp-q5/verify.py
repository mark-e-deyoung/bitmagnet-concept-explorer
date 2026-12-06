"""Independent fixture-only receipt reconciliation; not source authentication."""
import base64, copy, hashlib, json, pathlib, sys

# Authored independently of the fixture implementation and validator.
CASES = {
    "both-hit": {"alpha":"hit", "beta":"hit"},
    "mixed-empty": {"alpha":"hit", "beta":"empty"},
    "both-empty": {"alpha":"empty", "beta":"empty"},
    "mixed-503": {"alpha":"hit", "beta":"503"},
    "mixed-malformed": {"alpha":"hit", "beta":"malformed"},
    "both-failed": {"alpha":"503", "beta":"503"},
    "duplicate": {"alpha":"shared", "beta":"shared"},
    "selected-only": {"alpha":"hit"},
}
IMAGE="sha256:a7fc607aa6723f5a8982105bcc5ffba4d1b9fc7c6922a31a88d6e4cba49ef12a"
def digest(raw): return hashlib.sha256(raw).hexdigest()
def plan(run,source):
    return {"schema":"owned-fixture-reconciliation-v1","run_id":run,"source":source,
            "image":IMAGE,"cases":CASES,"scope":"synthetic_owned_sources_only"}
def encode(obj): return (json.dumps(obj,sort_keys=True,separators=(",",":"))+"\n").encode()
def read_rows(path):
    raw=pathlib.Path(path).read_bytes()
    if len(raw)>1_000_000: raise ValueError("evidence byte bound")
    return [json.loads(line) for line in raw.splitlines() if line.startswith(b"{")]
class Invalid(ValueError): pass
def require(ok,reason):
    if not ok: raise Invalid(reason)
def reconcile(p,ph,guard,relay):
    expected={(c,e) for c,engines in p["cases"].items() for e in engines}
    require(len(guard)==len(expected),"source_count")
    require(len(relay)==len(p["cases"]),"relay_count")
    witnesses={}
    want={}
    rejected={}
    for g in guard:
        require(g.get("run_id")==p["run_id"] and g.get("plan_sha256")==ph,"source_binding")
        require(g.get("scope")=="owned_fixture_response_only","source_scope")
        key=(g.get("case"),g.get("engine"))
        require(key in expected and key not in witnesses,"source_identity")
        witnesses[key]=g
        c,e=key
        case=p["cases"][c][e]
        raw=base64.b64decode(g["fixture_body_b64"],validate=True)
        require(len(raw)<=65536 and digest(raw)==g["body_sha256"],"body_digest")
        doc=json.loads(raw.decode("utf-8","strict"))
        status=503 if case=="503" else 200
        require(g["source_status"]==status,"source_status")
        if case in ("503","malformed"):
            if case=="malformed":
                require("results" not in doc,"malformed_control")
            require(g["relay_status"]==502 and g["verdict"]==("source_error" if case=="503" else "invalid_response"),"source_rejection")
            rejected.setdefault(c,set()).add("cqp "+e)
            continue
        require(g["relay_status"]==200 and g["verdict"]=="validated_response","source_acceptance")
        ident="shared" if case=="shared" else e
        rows=doc.get("results")
        require(isinstance(rows,list) and len(rows)==(0 if case=="empty" else 1) and g["rows"]==len(rows),"source_rows")
        for row in rows:
            uri="http://fixture-coverage:8090/detail/"+ident
            require(row=={"url":uri,"title":"SYNTHETIC "+ident,"content":"Fixture observation only"},"source_payload")
            want.setdefault(c,{}).setdefault(uri,set()).add("cqp "+e)
    require(set(witnesses)==expected,"source_identity_set")
    seen=set()
    for r in relay:
        require(r.get("run_id")==p["run_id"] and r.get("plan_sha256")==ph,"relay_binding")
        c=r.get("case")
        require(c in p["cases"] and c not in seen and r["status"]==200,"relay_identity")
        seen.add(c)
        up=r["upstream"]
        require(len(up)==len(p["cases"][c]),"fixture_count")
        require({(w["case"],w["engine"],w["outcome"]) for w in up}=={(c,e,o) for e,o in p["cases"][c].items()},"fixture_identity")
        observed={}
        for hit in r["results"]:
            uri=hit["url"]
            members=hit["engines"]
            require(isinstance(members,list) and len(members)==len(set(members)) and hit["engine"] in members and uri not in observed,"relay_membership")
            observed[uri]=set(members)
        require(observed==want.get(c,{}),"relay_result_binding")
        errors=r["unresponsive_engines"]
        require(len(errors)==len(rejected.get(c,set())) and {x[0] for x in errors}==rejected.get(c,set()),"relay_failure_binding")
    require(seen==set(p["cases"]),"relay_case_set")
    return {"cases":len(seen),"source_responses":len(witnesses),"accepted":len(witnesses)-sum(map(len,rejected.values())),"rejected":sum(map(len,rejected.values()))}
def controls(p,ph,g,r):
    def one(name,mutation):
        gg,rr=copy.deepcopy(g),copy.deepcopy(r)
        mutation(gg,rr)
        try: reconcile(p,ph,gg,rr)
        except (Invalid,ValueError,KeyError,TypeError):
            print(json.dumps({"negative":name,"result":"rejected"}))
            return
        raise AssertionError("accepted mutation: "+name)
    mutations=[
        ("missing-source",lambda g,r:g.pop()),
        ("duplicate-source",lambda g,r:g.__setitem__(1,copy.deepcopy(g[0]))),
        ("cross-run-source",lambda g,r:g[0].__setitem__("run_id","prior-run")),
        ("wrong-source-plan",lambda g,r:g[0].__setitem__("plan_sha256","0"*64)),
        ("wrong-engine",lambda g,r:g[0].__setitem__("engine","unknown")),
        ("wrong-case",lambda g,r:g[0].__setitem__("case","unknown")),
        ("wrong-body-digest",lambda g,r:g[0].__setitem__("body_sha256","0"*64)),
        ("changed-body-rehashed",lambda g,r:change_body(g)),
        ("missing-relay",lambda g,r:r.pop()),
        ("duplicate-relay",lambda g,r:r.__setitem__(1,copy.deepcopy(r[0]))),
        ("cross-run-relay",lambda g,r:r[0].__setitem__("run_id","prior-run")),
        ("wrong-relay-plan",lambda g,r:r[0].__setitem__("plan_sha256","0"*64)),
        ("dropped-engine",lambda g,r:next(x for x in r if x["case"]=="duplicate")["results"][0]["engines"].pop()),
        ("lost-failure",lambda g,r:next(x for x in r if x["case"]=="mixed-malformed").__setitem__("unresponsive_engines",[])),
        ("wrong-result-uri",lambda g,r:next(x for x in r if x["case"]=="selected-only")["results"][0].__setitem__("url","http://fixture-coverage:8090/detail/beta")),
        ("wrong-fixture-witness",lambda g,r:next(x for x in r if x["case"]=="selected-only")["upstream"][0].__setitem__("outcome","empty")),
    ]
    for name,mutation in mutations: one(name,mutation)
    return len(mutations)
def change_body(guard):
    row=next(x for x in guard if x["case"]=="both-hit" and x["engine"]=="alpha")
    raw=b'{"results":[]}'
    row.update(fixture_body_b64=base64.b64encode(raw).decode(),body_sha256=digest(raw),rows=0)
if __name__=="__main__":
    mode,run,source,filename=sys.argv[1:5]
    p=plan(run,source)
    if mode=="build":
        pathlib.Path(filename).write_bytes(encode(p))
    elif mode=="verify":
        raw=pathlib.Path(filename).read_bytes()
        require(raw==encode(p),"plan_identity")
        ph=digest(raw)
        g,r=map(read_rows,sys.argv[5:7])
        result=reconcile(p,ph,g,r)
        negatives=controls(p,ph,g,r)
        print(json.dumps({"Q5_RECEIPT_BINDING_PASS":1,**result,"negative_controls":negatives,
                          "scope":"same controlled run, no source authentication or generic coverage"}))
    else: raise ValueError(mode)
