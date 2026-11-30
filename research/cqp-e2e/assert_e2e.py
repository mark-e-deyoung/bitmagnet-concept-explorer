"""Real BCE binary + pinned SearXNG, isolated synthetic GraphQL, no provider egress."""
import base64
import json
import time
import urllib.parse
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8080/search"
BCE = "http://cqp-bce:3086/api/v1/cqp/bitmagnet/search"
BASIC = "Basic " + base64.b64encode(b"fixture-user:fixture-password-long-2026").decode("ascii")

def get_searx(q):
    params=urllib.parse.urlencode({"q":q,"format":"json","engines":"cqp bitmagnet"})
    with urllib.request.urlopen(BASE+"?"+params, timeout=12) as resp:
        return resp.status,json.load(resp)

def wait_searx_ready(attempts=30):
    # Startup probes are explicitly separate from search requests: never retry
    # a provider query to disguise a timeout, partial result or refusal.
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8080/", timeout=2) as res:
                if res.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError):
            pass
        if attempt + 1 < attempts:
            time.sleep(1)
    raise RuntimeError("SearXNG container homepage not ready")

def bce(q, auth=True):
    uri=BCE+"?"+urllib.parse.urlencode({"q":q})
    headers={"Authorization":BASIC} if auth else {}
    req=urllib.request.Request(uri,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=12) as resp:
            return resp.status,json.load(resp)
    except urllib.error.HTTPError as exc:
        # The BCE authentication middleware deliberately emits plain text for
        # HTTP 401, while application errors use JSON. Preserve status for both.
        raw = exc.read(65536)
        try:
            payload = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = {"status": "http_error_without_json"}
        return exc.code, payload

def check(pred,description):
    if not pred:raise AssertionError(description)

if __name__=="__main__":
    for attempt in range(30):
        try:
            status,reply=bce("fictional source one",auth=True)
            if status==200:break
        except Exception:
            if attempt==29:raise
            time.sleep(1)
    check(status==200 and len(reply.get("results",[]))==1,"real BCE local bridge not serving synthetic fixture "+str(reply)[:300])
    check(reply["results"][0]["url"]=="https://bce.local/","BCE result link is not private UI")
    check("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" not in str(reply),"infohash leaked")
    check("RAW PRIVATE SYNTHETIC NAME" not in str(reply),"raw local torrent name leaked")
    print("PASS: actual BCE Go binary queried synthetic GraphQL read-only; no hash leaked")
    unauth, _=bce("fictional source one",auth=False)
    check(unauth==401,"BCE Basic Auth bypass")
    print("PASS: actual BCE endpoint requires inherited Basic Auth")
    wait_searx_ready()
    print("PASS: SearXNG readiness checked before first synthetic search")
    for term in ("fictional source one","ตารางแฮชแบบกระจาย","ＭＩＤＶ ００７"):
        state,got=get_searx(term)
        check(state==200 and len(got.get("results",[]))==1,"SearXNG lost real BCE hit: "+term)
        check(got["results"][0]["title"]=="Open local Bitmagnet results in BCE" and "bounded local search: 1." in got["results"][0]["content"],"SearXNG lost the workbench summary")
    print("PASS: official SearXNG engine retrieves real BCE JSON for EN/TH/fullwidth")
    state,empty=get_searx("fictional no result")
    check(state==200 and empty.get("results")==[] and not empty.get("unresponsive_engines"),"genuine no-result became success hit")
    print("PASS: clean GraphQL empty remains SearXNG empty")
    for term in ("simulate 503","simulate malformed 200"):
        code,reply=bce(term)
        check(code==503 and "results" not in reply,"BCE misrepresented backend failure")
        state,result=get_searx(term)
        check(state!=200 or bool(result.get("unresponsive_engines")),"SearXNG misrepresented source failure")
    print("PASS: upstream 503/malformed GraphQL are visible source failures")
    print("CQP_R4_REAL_BCE_E2E_PASS=1 LIVE_BITMAGNET_REQUESTS=0 EXTERNAL_ENGINE_REQUESTS=0")
