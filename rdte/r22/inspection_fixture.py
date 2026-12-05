"""Generated-only qualification of the actual BCE application, CLI and browser."""
import base64, json, os, subprocess, sys, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0,str(Path("btse-source/rdte/bce_preview").resolve()))
import test_preview as r20
USER="fixture-operator"
PASSWORD="fixture-operator-password"
AUTH="Basic "+base64.b64encode((USER+":"+PASSWORD).encode()).decode()
ORIGIN="http://127.0.0.1:3086"
def call(path,body=None,auth=True,headers=None):
    h={"Authorization":AUTH} if auth else {}
    h.update(headers or {})
    req=Request(ORIGIN+path,data=None if body is None else json.dumps(body).encode(),headers=h)
    try:
        with urlopen(req,timeout=60) as res:return res.status,res.read()
    except HTTPError as exc:return exc.code,exc.read()
def check(condition,msg):
    if not condition:raise AssertionError(msg)
def wait_server(proc):
    for _ in range(100):
        if proc.poll() is not None:raise RuntimeError("BCE exited before ready")
        try:
            if call("/healthz",auth=False)[0]==200:return
        except OSError:pass
        time.sleep(.1)
    raise RuntimeError("BCE readiness deadline")
def stop(proc):
    proc.terminate()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.kill();proc.wait()
def cli(env,operation,*args,body=None):
    p=subprocess.run(["./bin/bce-cli","-server",ORIGIN,"-operation",operation,*args],
      env=env,input=None if body is None else json.dumps(body),text=True,capture_output=True,timeout=85)
    if p.returncode!=0:raise RuntimeError("CLI failed: "+p.stderr+" "+p.stdout)
    return json.loads(p.stdout)
def main():
    svc=r20.make_mock()
    m=svc.m
    class Cache(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            q=body["variables"]["input"]
            check(self.path=="/graphql" and q["infoHashes"]==[m["target"]],"wrong query target")
            item=dict(m["files"][0],infoHash=m["target"],extension="bin",fileType=None)
            raw=json.dumps({"data":{"torrent":{"files":{"items":[item],"hasNextPage":True}}}}).encode()
            self.send_response(200);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    with r20.serve(Cache) as cache,r20.serve(r20.handler(svc)) as btse:
        base=dict(os.environ,BCE_AUTH_USER=USER,BCE_AUTH_PASSWORD=PASSWORD,
                  BCE_BITMAGNET_GRAPHQL=cache+"/graphql",
                  BCE_BTSE_PREVIEW_URL=btse,BCE_BTSE_PREVIEW_TOKEN=r20.TOKEN_A,
                  BCE_BTSE_PREVIEW_TARGET=m["target"],BCE_BTSE_PREVIEW_EPOCH="1",
                  BCE_BTSE_INSPECTION="0")
        with open("evidence/disabled.log","wb") as log:
            proc=subprocess.Popen(["./bin/bce","-listen","127.0.0.1:3086"],env=base,stdout=log,stderr=log)
            try:
                wait_server(proc)
                check(call("/inspect")[0]==404,"default-off route exposed")
                check(b'href="/inspect"' not in call("/")[1],"default-off link exposed")
            finally:stop(proc)
        base["BCE_BTSE_INSPECTION"]="1"
        with open("evidence/enabled.log","wb") as log:
            proc=subprocess.Popen(["./bin/bce","-listen","127.0.0.1:3086"],env=base,stdout=log,stderr=log)
            try:
                wait_server(proc)
                check(call("/inspect",auth=False)[0]==401,"unauthenticated route")
                check(call("/api/v1/inspection/capabilities",auth=False)[0]==401,"unauthenticated capability")
                check(b'href="/inspect"' in call("/")[1],"navigation link missing")
                cap=cli(base,"inspect-capabilities")
                check(cap["target"]==m["target"] and not cap["implicit_acquisition"],"capability mismatch")
                out=cli(base,"inspect-manifest","-query",m["target"])
                check(out["cache_state"]=="CAPPED" and out["live_state"]=="VERIFIED","manifest evidence")
                check(len(out["cached"])==1 and len(out["manifest"]["files"])==3,"manifest rows")
                check(svc.calls==0,"implicit fetch")
                q=r20.sample_request(m,request_id="r22-cli")
                hdr={"Content-Type":"application/json","X-BCE-Intent":"preview-v1"}
                check(call("/api/v1/inspection/sample",q,auth=False,headers=hdr)[0]==401,"auth")
                check(call("/api/v1/inspection/sample",q,headers={"Content-Type":"application/json"})[0]==403,"intent")
                check(call("/api/v1/inspection/sample",q,headers=dict(hdr,Origin="https://other.invalid"))[0]==403,"origin")
                check(call("/api/v1/inspection/sample",dict(q,target="0"*40),headers=hdr)[0]==403,"target")
                check(call("/api/v1/inspection/sample",dict(q,max_piece_bytes=65537),headers=hdr)[0]==422,"budget")
                check(svc.calls==0,"negative controls acquired")
                first=cli(base,"inspect-sample","-input","-",body=q)
                second=cli(base,"inspect-sample","-input","-",body=q)
                check(first==second and base64.b64decode(first["content_base64"])==r20.SAMPLE,"CLI/replay")
                check(svc.calls==1,"CLI replay caused duplicate fetch")
                subprocess.run(["node","rdte/r22/inspection_browser.mjs"],env=base,check=True,timeout=120)
                check(svc.calls==2,"browser did not use same bounded service")
                print("R22_A "+json.dumps({"default_off":True,"authenticated":True,"negative_controls":5,
                  "cached_rows":1,"live_rows":3,"cli_exact_replay":True,"actual_bce":True,
                  "actual_cli":True,"actual_browser":True,"independent_fetches":svc.calls,
                  "payload_backend":"generated verified store"}),flush=True)
            finally:stop(proc)
if __name__=="__main__":main()
