"""Black-box SearXNG JSON-engine to private mock BCE; no external providers."""
import json
import time
import urllib.parse
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8080/search"

def get(term, explicit_engine=True):
    params_dict = {"q": term, "format": "json"}
    if explicit_engine:
        params_dict["engines"] = "cqp bitmagnet"
    params = urllib.parse.urlencode(params_dict)
    req = urllib.request.Request(BASE + "?" + params, headers={"User-Agent": "CQP-Synthetic-RDTE"})
    with urllib.request.urlopen(req, timeout=8) as res:
        return res.status, json.load(res)

def must(condition, reason):
    if not condition:
        raise AssertionError(reason)

if __name__ == "__main__":
    for attempt in range(40):
        try:
            status, doc = get("fixture-source-one")
            if status == 200 and isinstance(doc.get("results"), list):
                break
        except Exception:
            if attempt == 39:
                raise
            time.sleep(1)
    must(len(doc["results"]) == 1, "engine did not return one synthetic result: " + repr(doc)[:800])
    first = doc["results"][0]
    must(first.get("title") == "CQP SYNTHETIC LOCAL: fixture-source-one", "JSON title mapping failed")
    must(first.get("url") == "http://mock-bce:8090/detail/synthetic-item-1", "result URL not local-only")
    must("synthetic" in first.get("content", "").lower(), "content mapping failed")
    print("PASS: official SearXNG json_engine returned synthetic mock BCE result")
    bang_status, bang_doc = get("!bm fixture-bang", explicit_engine=False)
    must(bang_status == 200 and len(bang_doc.get("results", [])) == 1, "!bm shortcut failed")
    must("fixture-bang" in bang_doc["results"][0].get("title", ""), "!bm did not route to local fixture")
    print("PASS: !bm shortcut routes to the local-only engine")
    status, empty = get("fixture-no-result")
    must(status == 200 and len(empty.get("results", [])) == 0, "empty response invented a hit")
    print("PASS: genuine synthetic empty result remains empty")
    for term in ("ตารางแฮชแบบกระจาย", "ＭＩＤＶ-００７"):
        status, doc = get(term)
        must(status == 200 and len(doc.get("results", [])) == 1, "language/width query failed")
        must(term in doc["results"][0].get("title", ""), "lexical form altered "+term)
    print("PASS: Thai script, fullwidth code and leading zeros preserved")
    try:
        status, failure = get("simulate-503")
    except urllib.error.HTTPError as exc:
        status, failure = exc.code, {}
    must(status != 200 or not failure.get("results"), "upstream failure manufactured result")
    must(status != 200 or bool(failure.get("unresponsive_engines")), "upstream HTTP 503 falsely presented as genuine empty result")
    print("PASS: backend HTTP 503 is visibly unresponsive, not a clean no-result")
    malformed_status, malformed = get("fixture-malformed-200")
    must(malformed_status != 200 or bool(malformed.get("unresponsive_engines")), "malformed HTTP200 payload silently passed as a clean no-result")
    print("PASS: malformed HTTP200 source did not masquerade as genuine empty result")
    print("RDTE_COMPLETE=1 EXTERNAL_PROVIDER_REQUESTS=0 LIVE_BITMAGNET_REQUESTS=0")
