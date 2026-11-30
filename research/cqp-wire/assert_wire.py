"""Inspect real SearXNG json_engine -> hermetic mock HTTP request headers.

Does not contact real search engines or measure external TLS fingerprints.
"""
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8080/search"
MOCK = "http://wire-echo:8093/witness"


def request_json(url):
    req = Request(url, headers={"User-Agent": "CQP-Wire-Test-Harness/1.0"})
    with urlopen(req, timeout=8) as response:
        if response.status != 200:
            raise AssertionError("unexpected HTTP status " + str(response.status))
        return json.load(response)


def search(term, language):
    qs = urlencode({
        "q": term, "language": language,
        "engines": "cqp wire witness", "format": "json",
    })
    return request_json(BASE + "?" + qs)


def one_result(document, term):
    results = document.get("results")
    assert isinstance(results, list) and len(results) == 1, document
    result = results[0]
    assert result.get("title") == "SYNTHETIC WIRE " + term, result
    assert result.get("url") == "http://wire-echo:8093/doc/synthetic-only", result


def main():
    for attempt in range(35):
        try:
            one_result(search("fixture-wire-en", "en"), "fixture-wire-en")
            break
        except Exception:
            if attempt == 34:
                raise
            time.sleep(1)
    one_result(search("ภาษาไทย", "th"), "ภาษาไทย")
    document = request_json(MOCK)
    records = document.get("records", [])
    assert len(records) >= 2, records
    for r in records:
        assert r["method"] == "GET"
        assert r["http_version"].startswith("HTTP/")
        assert isinstance(r["user_agent"], str) and r["user_agent"], r
        assert not r["cookie_present"], r
        assert not r["authorization_present"], r
        assert not r["forwarded_identity_present"], r
    print("WIRE_OBSERVATIONS=" + json.dumps(records, ensure_ascii=False, sort_keys=True))
    print("CQP_WIRE_RDTE_PASS=1 REAL_SEARCH_PROVIDERS=0 LIVE_BITMAGNET=0")
    print("Scope: HTTP wire headers only; no TLS, provider response or VPN claim.")


if __name__ == "__main__":
    main()
