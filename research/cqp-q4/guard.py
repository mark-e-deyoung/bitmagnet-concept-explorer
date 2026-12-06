"""Bounded owned-source validation experiment, NOT a general proxy or native engine patch."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import base64,hashlib,json,http.client,os,sys
from urllib.parse import urlsplit,parse_qs,urlencode

MAX_BYTES=65536
MAX_ROWS=64
CASES={"both-hit","mixed-empty","both-empty","mixed-503","mixed-malformed","both-failed","duplicate","selected-only"}
class Invalid(ValueError): pass
def unique(pairs):
    out={}
    for key,value in pairs:
        if key in out: raise Invalid("duplicate_key")
        out[key]=value
    return out
def invalid_constant(_): raise Invalid("nonfinite_constant")
def validate(raw):
    if len(raw)>MAX_BYTES: raise Invalid("byte_bound")
    try:
        doc=json.loads(raw.decode("utf-8","strict"),object_pairs_hook=unique,parse_constant=invalid_constant)
    except (ValueError,UnicodeError,RecursionError) as err:
        raise Invalid("json_or_encoding") from err
    if not isinstance(doc,dict) or not isinstance(doc.get("results"),list): raise Invalid("results_shape")
    if len(doc["results"])>MAX_ROWS: raise Invalid("row_bound")
    for row in doc["results"]:
        if not isinstance(row,dict): raise Invalid("row_shape")
        for key in ("url","title","content"):
            val=row.get(key)
            if not isinstance(val,str) or len(val)>4096: raise Invalid("field_shape")
            try: val.encode("utf-8","strict")
            except UnicodeError as err: raise Invalid("field_scalar") from err
        if row["url"] not in {"http://fixture-coverage:8090/detail/"+x for x in ("alpha","beta","shared")} or not row["title"].strip():
            raise Invalid("fixture_identity")
    return len(doc["results"])

class Guard(BaseHTTPRequestHandler):
    def send(self,status,raw):
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        u=urlsplit(self.path)
        q=parse_qs(u.query)
        case=q.get("q",[])
        if u.path not in ("/alpha","/beta") or len(case)!=1 or case[0] not in CASES or set(q)!={"q"}:
            return self.send(422,b'{"error":"unrecognized fixture request"}')
        conn=http.client.HTTPConnection("fixture-coverage",8090,timeout=3)
        receipt={"case":case[0],"engine":u.path[1:],"scope":"owned_fixture_response_only",
            "run_id":os.environ["Q5_RUN_ID"],"plan_sha256":os.environ["Q5_PLAN_SHA256"]}
        try:
            conn.request("GET",u.path+"?"+urlencode({"q":case[0]}))
            res=conn.getresponse()
            raw=res.read(MAX_BYTES+1)
            receipt["source_status"]=res.status
            receipt["body_sha256"]=hashlib.sha256(raw).hexdigest()
            # Exact generated fixture bytes only; not a production logging policy.
            receipt["fixture_body_b64"]=base64.b64encode(raw).decode("ascii")
            if res.status!=200:
                receipt.update(verdict="source_error",relay_status=502)
                self.send(502,b'{"error":"source response not accepted"}')
            else:
                count=validate(raw)
                receipt.update(verdict="validated_response",rows=count,relay_status=200)
                self.send(200,raw)
        except (Invalid,OSError,http.client.HTTPException,ValueError) as err:
            receipt.update(verdict="invalid_response",relay_status=502)
            self.send(502,b'{"error":"source response not accepted"}')
        finally:
            conn.close()
            print(json.dumps(receipt),flush=True)
    def log_message(self,*args): pass
def selftest():
    valid=[b'{"results":[]}',b'{"results":[{"url":"http://fixture-coverage:8090/detail/alpha","title":"fixture","content":""}]}']
    for i,raw in enumerate(valid): assert validate(raw)==i
    invalid=[
        b'{"unexpected":[]}',b'{"results":null}',b'{"results":{}}',
        b'{"results":[],"results":[]}',b'{"results":[null]}',
        b'{"results":[{"url":"https://example.invalid","title":"fixture","content":""}]}',
        b'{"results":[{"url":"http://fixture-coverage:8090/detail/alpha","title":"","content":""}]}',
        b'{"results":[],"x":NaN}',b'{"results":[],"x":"\xff"}',
        b'{"results":[]}', # replaced below by a byte-bound negative
        b'{"results":['+b','.join([valid[1][12:-2]]*65)+b']}',
        b'{"results":[]} trailing',
        b'{"results":[{"url":"http://fixture-coverage:8090/detail/alpha","title":"fixture","content":42}]}',
        b'{"results":[{"url":"http://fixture-coverage:8090/detail/alpha","title":"\\ud800","content":""}]}',
    ]
    invalid[9]=b' '* (MAX_BYTES+1)
    for i,raw in enumerate(invalid):
        try: validate(raw)
        except Invalid: continue
        raise AssertionError(("unexpected acceptance",i))
    print("Q4_STRICT_SHAPE_CONTROLS=16 PASS=16",flush=True)
if __name__=="__main__":
    if "--selftest" in sys.argv: selftest()
    else: ThreadingHTTPServer(("0.0.0.0",8091),Guard).serve_forever()
