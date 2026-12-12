"""Synthetic OAI-PMH 2.0 ListRecords experiment, bounded day-granularity profile.
Actual loopback HTTP/XML. Reuse Wave J/H native index functions. No production client.
Protocol: https://openarchives.org/OAI/openarchivesprotocol.html
Recovery: https://openarchives.org/OAI/2.0/guidelines-harvester.htm
"""
import datetime as dt
import hashlib
import json
import pathlib
import runpy
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

J=runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1]/"wave-j"/"incremental_index.py"))
connect,create,put,drop,audit,find,records=map(J.__getitem__,("connect","create","put","drop","audit","find","records"))
NS="http://www.openarchives.org/OAI/2.0/"
OD="http://www.openarchives.org/OAI/2.0/oai_dc/"
DC="http://purl.org/dc/elements/1.1/"
def n(tag): return "{"+NS+"}"+tag
def q(ns,tag): return "{"+ns+"}"+tag
ET.register_namespace("",NS)
ET.register_namespace("oai_dc",OD)
ET.register_namespace("dc",DC)
D1,D2,D3,D4,D5,D6=("2026-01-0"+str(x) for x in range(1,7))
A,B,C,D,E=("oai:fixture:"+x for x in "abcde")
# Authored record events, not a live repository or semantic relevance oracle.
INITIAL=[(A,D1,"old Café"),(B,D1,"delete this Thai ภาษาไทย"),(E,D1,"unchanged sentinel")]
PAGES={
    "initial":[INITIAL],
    "delta":[[(A,D2,"new Café"),(B,D2,None)],[(C,D3,"new 著作権"),(D,D3,None)]],
    "overlap":[[(A,D2,"new Café"),(B,D2,None)],[(C,D3,"new 著作権"),(D,D3,None)]],
    "stale":[[(D,D2,"old resurrect marker")]],
    "conflict":[[(A,D2,"conflicting same day")]],
    "later":[[(D,D4,"later resurrect 公共领域")]],
    "empty":[[]],
    "cycle":[[(C,D3,"new 著作権")],[(C,D3,"new 著作権")]],
    "duplicate":[[(C,D3,"new 著作権")],[(C,D3,"new 著作権")]],
    "bad_deleted":[[(B,D2,None)]],
    "out_of_window":[[(A,D1,"not in window")]],
    "bad_xml":[[]],
    "mid_empty":[[(A,D2,"new Café")],[]],
}
class Rejected(ValueError): pass
class Expired(Rejected): pass
def must(ok,reason):
    if not ok: raise Rejected(reason)
class State:
    mode="initial"
    expired_once=False
    calls=[]
    base=""
S=State()
TOKEN="opaque +/=&% token:next"
def add(parent,name,text=None,**attrs):
    child=ET.SubElement(parent,n(name),attrs)
    child.text=text
    return child
def envelope(params):
    root=ET.Element(n("OAI-PMH"))
    add(root,"responseDate","2026-01-06T00:00:00Z")
    add(root,"request",S.base,**params)
    return root
def record_xml(parent,item):
    key,stamp,text=item
    row=add(parent,"record")
    h=add(row,"header",**({"status":"deleted"} if text is None else {}))
    add(h,"identifier",key);add(h,"datestamp",stamp)
    if text is not None or S.mode=="bad_deleted":
        m=add(row,"metadata")
        dc=ET.SubElement(m,q(OD,"dc"))
        ET.SubElement(dc,q(DC,"title")).text=text if text is not None else "forbidden tombstone payload"
class Server(BaseHTTPRequestHandler):
    def send(self,body,status=200):
        self.send_response(status);self.send_header("Content-Type","text/xml; charset=utf-8")
        self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
    def do_GET(self):
        u=urllib.parse.urlsplit(self.path)
        args=urllib.parse.parse_qs(u.query,keep_blank_values=True)
        if u.path!="/oai" or any(len(v)!=1 for v in args.values()):
            return self.send(b"invalid",400)
        p={k:v[0] for k,v in args.items()}
        S.calls.append(dict(p))
        root=envelope(p)
        if p=={"verb":"Identify"}:
            node=add(root,"Identify")
            for tag,text in [("repositoryName","Synthetic owned feed"),("baseURL",S.base),
                ("protocolVersion","2.0"),("adminEmail","fixture@example.invalid"),
                ("earliestDatestamp",D1),("deletedRecord","persistent"),("granularity","YYYY-MM-DD")]:
                add(node,tag,text)
        elif p.get("verb")=="ListRecords":
            token=p.get("resumptionToken")
            if token is not None:
                if set(p)!={"verb","resumptionToken"} or token!=TOKEN:
                    add(root,"error","bad token",code="badResumptionToken")
                    return self.send(ET.tostring(root,encoding="utf-8"))
                if S.mode=="delta" and not S.expired_once:
                    S.expired_once=True
                    add(root,"error","intentional expiry",code="badResumptionToken")
                    return self.send(ET.tostring(root,encoding="utf-8"))
                index=1
            else:
                if set(p)!={"verb","metadataPrefix","from","until"} or p["metadataPrefix"]!="oai_dc":
                    return self.send(b"invalid",400)
                index=0
            if S.mode=="bad_xml":
                return self.send(b'<!DOCTYPE x [<!ENTITY x "fixture">]><x>&x;</x>')
            rows=PAGES[S.mode][index]
            if S.mode in ("empty","mid_empty") and not rows:
                add(root,"error","no records",code="noRecordsMatch")
            else:
                lr=add(root,"ListRecords")
                for item in rows: record_xml(lr,item)
                if S.mode=="cycle" or index+1<len(PAGES[S.mode]):
                    add(lr,"resumptionToken",TOKEN,cursor=str(index*2))
                elif token is not None:
                    add(lr,"resumptionToken","")
        else: add(root,"error","bad verb",code="badVerb")
        self.send(ET.tostring(root,encoding="utf-8",xml_declaration=True))
    def log_message(self,*args): pass
def request(base,params):
    url=base+"?"+urllib.parse.urlencode(params)
    with urllib.request.urlopen(url,timeout=4) as res:
        raw=res.read(65537)
    return parse_response(raw,base,params)
def parse_response(raw,base,params):
    """Existing bounded XML/request parser, separate from transport."""
    must(len(raw)<=65536 and b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper(),"xml_bound_or_dtd")
    try: root=ET.fromstring(raw)
    except ET.ParseError as exc: raise Rejected("xml_shape") from exc
    must(root.tag==n("OAI-PMH"),"root_namespace")
    req=root.find(n("request"))
    must(req is not None and req.text==base and req.attrib==params,"request_binding")
    return root
def identify(base):
    root=request(base,{"verb":"Identify"})
    i=root.find(n("Identify"))
    must(i is not None and i.findtext(n("deletedRecord"))=="persistent" and i.findtext(n("granularity"))=="YYYY-MM-DD","profile")
def date(s):
    try:
        value=dt.date.fromisoformat(s)
        must(value.isoformat()==s,"date_granularity")
        return value
    except (ValueError,TypeError) as exc: raise Rejected("date_granularity") from exc
def parse_rows(lr,start,end):
    out=[]
    for row in lr.findall(n("record")):
        headers=row.findall(n("header"))
        must(len(headers)==1,"header")
        h=headers[0];key=h.findtext(n("identifier"));stamp=h.findtext(n("datestamp"))
        must(key is not None and key.startswith("oai:fixture:") and len(key)<=128,"record_identity")
        must(date(start)<=date(stamp)<=date(end),"out_of_window")
        status=h.get("status")
        meta=row.findall(n("metadata"))
        if status=="deleted":
            must(not meta,"deleted_metadata")
            value=None
        else:
            must(status is None and len(meta)==1,"record_status")
            titles=meta[0].findall(q(OD,"dc")+"/"+q(DC,"title"))
            must(len(titles)==1 and titles[0].text and len(titles[0].text)<=8192,"metadata_shape")
            value=titles[0].text
        out.append((key,stamp,value))
    return out
def once(base,start,end):
    initial={"verb":"ListRecords","metadataPrefix":"oai_dc","from":start,"until":end}
    p=initial.copy();seen=set();staged={};pages=0
    while True:
        pages+=1
        must(pages<=8,"page_bound")
        root=request(base,p)
        errors=root.findall(n("error"))
        if errors:
            must(len(errors)==1 and root.find(n("ListRecords")) is None,"error_shape")
            code=errors[0].get("code")
            if code=="badResumptionToken" and "resumptionToken" in p: raise Expired(code)
            if code=="noRecordsMatch" and pages==1: return {},pages
            raise Rejected(code or "protocol_error")
        lists=root.findall(n("ListRecords"))
        must(len(lists)==1,"list_shape")
        lr=lists[0]
        for key,stamp,value in parse_rows(lr,start,end):
            if key in staged: must(staged[key]==(stamp,value),"conflicting_page_identity")
            staged[key]=(stamp,value)
            must(len(staged)<=64,"record_bound")
        tokens=lr.findall(n("resumptionToken"))
        must(len(tokens)<=1,"token_shape")
        token=tokens[0].text if tokens else None
        if not token: return staged,pages
        must(len(token)<=512 and token not in seen,"token_cycle_or_bound")
        seen.add(token)
        p={"verb":"ListRecords","resumptionToken":token}
def stage(base,start,end):
    for attempt in range(2):
        try:
            staged,pages=once(base,start,end)
            return staged,pages,attempt
        except Expired:
            if attempt: raise
    raise AssertionError("bounded restart")
VERSION_SCHEMA = (
    "CREATE TABLE versions(id TEXT PRIMARY KEY,stamp TEXT NOT NULL,deleted INTEGER NOT NULL,value TEXT)",
    "CREATE TABLE watermark(singleton INTEGER PRIMARY KEY CHECK(singleton=1),until_day TEXT NOT NULL)",
)
def init(db):
    create(db)
    db.executescript("; ".join(VERSION_SCHEMA) + "; INSERT INTO watermark VALUES(1,'2026-01-01');")
    db.commit()
def init_in_transaction(db,origin):
    """Reuse the existing index and version schemas without implicit commits."""
    must(db.in_transaction,"initialization_transaction_required")
    J["donor"]["create_in_transaction"](db)
    for statement in VERSION_SCHEMA:
        db.execute(statement)
    db.execute("INSERT INTO watermark VALUES(1,?)",(origin,))
def apply_staged(db,staged,end):
    """Reuse the Wave K index/version mutation in an existing transaction."""
    must(db.in_transaction,"publication_transaction_required")
    for key,(stamp,value) in staged.items():
        previous=db.execute("SELECT stamp,deleted,value FROM versions WHERE id=?",(key,)).fetchone()
        deletion=int(value is None)
        if previous:
            if stamp<previous[0]: continue
            if stamp==previous[0]:
                must(previous==(stamp,deletion,value),"same_day_conflict")
                continue
        if db.execute("SELECT 1 FROM docs WHERE id=?",(key,)).fetchone(): drop(db,key)
        if value is not None: put(db,key,value)
        db.execute("INSERT INTO versions VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET stamp=excluded.stamp,deleted=excluded.deleted,value=excluded.value",(key,stamp,deletion,value))
    old=db.execute("SELECT until_day FROM watermark WHERE singleton=1").fetchone()[0]
    db.execute("UPDATE watermark SET until_day=? WHERE singleton=1",(max(old,end),))
def publish(db,staged,end):
    db.execute("BEGIN IMMEDIATE")
    try:
        apply_staged(db,staged,end)
        db.commit()
    except BaseException:
        db.rollback()
        raise
def snapshot(db):
    return (records(db),db.execute("SELECT * FROM versions ORDER BY id").fetchall(),
        db.execute("SELECT until_day FROM watermark").fetchone()[0])
def check(db,expected,watermark):
    audit(db,list(expected.items()));db.commit()
    assert records(db)==expected and snapshot(db)[2]==watermark
    for term in ["Café","ภาษาไทย","著作権","公共领域","unchanged sentinel","old resurrect marker"]:
        assert find(db,term)[0]==J["oracle"](list(expected.items()),term)
def run(base,path):
    db=connect(path);init(db);identify(base)
    def fetch(mode,start,end):
        S.mode=mode;S.calls=[]
        return stage(base,start,end)
    def success(mode,start,end,expected,watermark):
        staged,pages,restarts=fetch(mode,start,end)
        publish(db,staged,end);check(db,expected,watermark)
        print(json.dumps({"case":mode,"outcome":"PASS","pages":pages,"restarts":restarts,"requests":len(S.calls),"watermark":watermark,"records":len(expected)}))
        return pages,restarts
    def failure(mode,start,end,reason):
        before=snapshot(db)
        try:
            staged,_,_=fetch(mode,start,end);publish(db,staged,end)
        except Rejected as exc:
            assert str(exc)==reason,(mode,str(exc),reason)
        else: raise AssertionError("unexpected accepted "+mode)
        assert snapshot(db)==before
        audit(db,list(before[0].items()));db.commit()
        print(json.dumps({"case":mode,"outcome":"rejected_as_expected","reason":reason,"watermark":before[2]}))
    initial={k:v for k,_,v in INITIAL}
    success("initial",D1,D1,initial,D1)
    final={A:"new Café",C:"new 著作権",E:"unchanged sentinel"}
    assert success("delta",D2,D3,final,D3)==(2,1)
    assert S.calls==[
        {"verb":"ListRecords","metadataPrefix":"oai_dc","from":D2,"until":D3},
        {"verb":"ListRecords","resumptionToken":TOKEN},
        {"verb":"ListRecords","metadataPrefix":"oai_dc","from":D2,"until":D3},
        {"verb":"ListRecords","resumptionToken":TOKEN},
    ],S.calls
    assert db.execute("SELECT id FROM versions WHERE deleted=1 ORDER BY id").fetchall()==[(B,),(D,)]
    db.close();db=connect(path);check(db,final,D3)
    success("overlap",D2,D3,final,D3)
    success("stale",D2,D3,final,D3)
    success("duplicate",D2,D3,final,D3)
    failure("conflict",D2,D3,"same_day_conflict")
    failure("cycle",D2,D3,"token_cycle_or_bound")
    failure("bad_deleted",D2,D3,"deleted_metadata")
    failure("out_of_window",D2,D3,"out_of_window")
    failure("bad_xml",D2,D3,"xml_bound_or_dtd")
    failure("mid_empty",D2,D3,"noRecordsMatch")
    final[D]="later resurrect 公共领域"
    success("later",D4,D4,final,D4)
    success("empty",D5,D5,final,D5)
    assert db.execute("SELECT id FROM versions WHERE deleted=1").fetchall()==[(B,)]
    db.close();db=connect(path);check(db,final,D5);db.close()
    print(json.dumps({"WAVE_K_OAI_PMH_PASS":1,"positive":7,"negative":6,
        "scope":"loopback synthetic bounded persistent-deletion day profile; no external repository or universal conformance"}))
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        server=ThreadingHTTPServer(("127.0.0.1",0),Server)
        S.base="http://127.0.0.1:"+str(server.server_port)+"/oai"
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try: run(S.base,pathlib.Path(tmp)/"oai.sqlite")
        finally: server.shutdown();server.server_close();worker.join(5)
