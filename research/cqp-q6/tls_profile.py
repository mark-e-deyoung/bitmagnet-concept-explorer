"""Q6: owned loopback TLS and bounded capability negotiation experiment.
TLS authenticates the connection to the configured certificate/name. Local JSON
observations are not transferable cryptographic source attestations.
No production protocol, external host, credentials or private inputs.
"""
import hashlib, http.client, json, pathlib, secrets, ssl, subprocess, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CAP = {"source":"fixture-a","profiles":["owned-search-v1"],"max_rows":4}
PLAN = hashlib.sha256(b"synthetic plan v1").hexdigest()
ROWS = [{"id":"fixture-1","title":"Café ภาษาไทย 著作権"}]
def enc(v):
    return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def sha(v): return hashlib.sha256(enc(v)).hexdigest()
class Reject(ValueError): pass
def must(ok,why):
    if not ok: raise Reject(why)
class State:
    mode="good"
    prior=None
    posts=0
S=State()
class Server(BaseHTTPRequestHandler):
    def reply(self,v,status=200):
        raw=enc(v)
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if self.path!="/capabilities": return self.reply({},404)
        cap=dict(CAP)
        if S.mode=="wrong-source": cap["source"]="fixture-b"
        if S.mode=="wrong-profile": cap["profiles"]=["unknown-v2"]
        if S.mode=="wrong-bound": cap["max_rows"]=True
        self.reply(cap)
    def do_POST(self):
        S.posts+=1
        if self.path!="/search": return self.reply({},404)
        if S.mode=="redirect": return self.reply({},302)
        n=int(self.headers["Content-Length"])
        assert 0<n<=4096
        req=json.loads(self.rfile.read(n))
        assert req["source"]=="fixture-a" and req["profile"]=="owned-search-v1"
        assert req["plan_sha256"]==PLAN and len(req["nonce"])==32
        response={"source":"fixture-a","profile":req["profile"],"nonce":req["nonce"],
                  "plan_sha256":req["plan_sha256"],"request_sha256":sha(req),"rows":ROWS,
                  "rows_sha256":sha(ROWS)}
        if S.mode=="replay": response=S.prior
        elif S.mode=="wrong-request": response["request_sha256"]="0"*64
        elif S.mode=="wrong-plan": response["plan_sha256"]="0"*64
        elif S.mode=="wrong-digest": response["rows_sha256"]="0"*64
        elif S.mode=="wrong-response-profile": response["profile"]="unknown-v2"
        elif S.mode=="too-many": 
            response["rows"]=ROWS*5;response["rows_sha256"]=sha(response["rows"])
        elif S.mode=="good": S.prior=response
        self.reply(response)
    def log_message(self,*a): pass
def client(port,ctx,host="localhost"):
    def exchange(method,path,obj=None):
        con=http.client.HTTPSConnection(host,port,context=ctx,timeout=4)
        try:
            con.connect()
            tls=con.sock.version()
            cert=hashlib.sha256(con.sock.getpeercert(binary_form=True)).hexdigest()
            con.request(method,path,body=None if obj is None else enc(obj),
                        headers={"Content-Type":"application/json"})
            res=con.getresponse()
            must(res.status==200,"http_status")
            must(res.getheader("Content-Type")=="application/json","media_type")
            raw=res.read(16385);must(len(raw)<=16384,"body_bound")
            return json.loads(raw.decode("utf-8","strict")),tls,cert
        finally: con.close()
    cap,tls,cert=exchange("GET","/capabilities")
    must(cap.get("source")=="fixture-a","source_identity")
    must(cap.get("profiles")==["owned-search-v1"],"capability_profile")
    must(type(cap.get("max_rows")) is int and cap["max_rows"]==4,"capability_bound")
    req={"source":"fixture-a","profile":"owned-search-v1","nonce":secrets.token_hex(16),
         "plan_sha256":PLAN,"query":"synthetic"}
    r,tls2,cert2=exchange("POST","/search",req)
    must(cert==cert2,"peer_continuity")
    for field in ("source","profile","nonce","plan_sha256"):
        must(r.get(field)==req[field],"response_"+field)
    must(r.get("request_sha256")==sha(req),"request_binding")
    rows=r.get("rows")
    must(isinstance(rows,list) and len(rows)<=cap["max_rows"],"row_bound")
    must(r.get("rows_sha256")==sha(rows),"row_digest")
    must(rows==ROWS,"fixture_oracle")
    return {"tls":tls2,"peer_cert_sha256":cert2,"request_sha256":sha(req),
            "rows_sha256":sha(rows),"rows":len(rows)}
def run():
    with tempfile.TemporaryDirectory() as d:
        cert=pathlib.Path(d)/"cert.pem";key=pathlib.Path(d)/"key.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
            "-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost",
            "-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        server=ThreadingHTTPServer(("127.0.0.1",0),Server)
        serverctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        serverctx.minimum_version=ssl.TLSVersion.TLSv1_2
        serverctx.load_cert_chain(cert,key)
        server.socket=serverctx.wrap_socket(server.socket,server_side=True)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        ctx=ssl.create_default_context(cafile=str(cert))
        ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        port=server.server_port
        try:
            result=client(port,ctx)
            assert result["rows"]==1 and S.posts==1
            print(json.dumps({"positive":"admitted_tls_source",**result}))
            negatives=0
            for name,reason,preflight in [
                ("wrong-source","source_identity",True),("wrong-profile","capability_profile",True),
                ("wrong-bound","capability_bound",True),("replay","response_nonce",False),
                ("wrong-request","request_binding",False),("wrong-plan","response_plan_sha256",False),
                ("wrong-digest","row_digest",False),("wrong-response-profile","response_profile",False),
                ("too-many","row_bound",False),("redirect","http_status",False)]:
                S.mode=name;old=S.posts
                try: client(port,ctx)
                except Reject as e: assert str(e)==reason,(name,str(e))
                else: raise AssertionError("accepted "+name)
                assert S.posts==old+(0 if preflight else 1)
                negatives+=1;print(json.dumps({"negative":name,"result":"rejected","reason":reason}))
            S.mode="good"
            for name,trust,host in [("untrusted_certificate",ssl.create_default_context(),"localhost"),
                                    ("wrong_hostname",ctx,"127.0.0.1")]:
                old=S.posts
                try: client(port,trust,host)
                except ssl.SSLCertVerificationError: pass
                else: raise AssertionError("accepted "+name)
                assert S.posts==old
                negatives+=1;print(json.dumps({"negative":name,"result":"rejected"}))
            print(json.dumps({"Q6_TLS_PROFILE_PASS":1,"positive":1,"negative":negatives,
                              "scope":"owned loopback authenticated TLS session; no portable source attestation or SearXNG integration claim"}))
        finally: server.shutdown();server.server_close();worker.join(5)
if __name__=="__main__": run()
