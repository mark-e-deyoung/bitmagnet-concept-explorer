#!/usr/bin/env python3
"""Public synthetic capability witness. No external provider traffic."""
import base64, json, os, pathlib, socket, subprocess, sys, time, urllib.error, urllib.request
from contextlib import contextmanager

server, cli, output = sys.argv[1:]
out = pathlib.Path(output)
out.mkdir(parents=True, exist_ok=True)
user, password = "fixture-user", "fixture-password-long-2026"
auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
env = {k:v for k,v in os.environ.items() if not k.startswith("BCE_") and k.lower() not in ("http_proxy","https_proxy","all_proxy")}
env.update(BCE_AUTH_USER=user, BCE_AUTH_PASSWORD=password)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
receipts = []

def request(origin, path, method="GET", body=None, credential=auth):
    headers = {"Content-Type":"application/json"}
    if credential is not None:
        headers["Authorization"] = credential
    req = urllib.request.Request(origin+path, data=None if body is None else json.dumps(body).encode(), headers=headers, method=method)
    try:
        with opener.open(req, timeout=15) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)

@contextmanager
def app(extra):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    with (out / ("server-"+str(len(receipts))+".log")).open("wb") as log:
        proc = subprocess.Popen([server,"-listen",f"127.0.0.1:{port}"],env=env|extra,stdout=log,stderr=log)
        try:
            for _ in range(100):
                if proc.poll() is not None: raise RuntimeError("server exited")
                try:
                    if request(origin,"/healthz",credential=None)[0]==200: break
                except OSError: pass
                time.sleep(.05)
            else: raise RuntimeError("server not ready")
            yield origin
        finally:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()

def invoke(origin, operation, credentials=env, *args):
    return subprocess.run([cli,"-server",origin,"-operation",operation,*args],env=credentials,capture_output=True,text=True,timeout=25)

def record(case, **data):
    row = {"case":case,**data}
    receipts.append(row)
    (out/"capabilities.json").write_text(json.dumps(receipts,indent=2)+"\n")
    print(json.dumps(row),flush=True)

# Keep a loopback port reserved but not listening, to distinguish configured
# endpoint syntax from reachability. No source requests can leave loopback.
with socket.socket() as blocked:
    blocked.bind(("127.0.0.1",0))
    unreachable = f"http://127.0.0.1:{blocked.getsockname()[1]}/graphql"
    for label, config, configured in [
        ("unconfigured",{},False),
        ("configured_unreachable",{"BCE_BITMAGNET_GRAPHQL":unreachable},True),
        ("rejected_public_target",{"BCE_BITMAGNET_GRAPHQL":"http://192.0.2.1:3333/graphql"},False),
    ]:
        with app(config) as origin:
            code, raw, headers = request(origin,"/api/v1/capabilities")
            assert code==200
            cap=json.loads(raw)
            assert cap["execute"] is configured, (label,cap)
            assert cap["execution_target_validation"]=="configuration_only_no_live_probe"
            assert cap["query_plan"] is True and cap["discovery_preview"] is True
            assert cap["cpe_write"] is False and cap["mutation"] is False
            assert cap["cpe_discovery_research_preview_only"] is True
            assert cap["sovereign_inference_configured"] is False
            assert set(cap["audiences"])=={"human","automation","agent"}
            assert headers.get("Cache-Control")=="no-store"
            run=invoke(origin,"capabilities")
            assert run.returncode==0,run.stderr
            assert json.loads(run.stdout)==cap
            assert request(origin,"/api/v1/capabilities",credential=None)[0]==401
            assert request(origin,"/api/v1/capabilities",credential="Basic eDp5")[0]==401
            denied=invoke(origin,"capabilities",{k:v for k,v in env.items() if not k.startswith("BCE_AUTH_")})
            assert denied.returncode==4,denied
            assert invoke(origin,"nonexistent-operation").returncode==2
            plan=invoke(origin,"plan",env,"-query","Synthetic witness")
            assert plan.returncode==0,plan.stderr
            assert json.loads(plan.stdout)["read_only"] is True
            record(label,configured=configured,validation=cap["execution_target_validation"],http_cli_parity=True,auth_denial=True,unsupported_operation_refused=True,read_only=True)
            if label=="configured_unreachable":
                status, raw, _=request(origin,"/api/v1/query/execute",method="POST",body={"query":"Synthetic witness"})
                result=json.loads(raw)
                assert status>=400 or result.get("state") in ("failed","partial"), (status,result)
                record("configured_does_not_mean_reachable",http_status=status,state=result.get("state"),success_not_inferred=True)
print("PASS bounded capability witness",flush=True)
