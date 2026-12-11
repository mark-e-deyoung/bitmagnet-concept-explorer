#!/usr/bin/env python3
"""Actual BCE + actual pinned SearXNG, generated-only, Docker-internal acceptance.

The test runs *inside* the isolated SearXNG network, with no host published ports.
It is not a physical TrueNAS/Gateway, real publisher or external-provider test.
"""
import base64
import json
import os
import socket
import time
import urllib.error
import urllib.request

BCE = "http://bce:3086"
SEARX = "http://127.0.0.1:8080"
STATS = "http://mock:8091/stats"
AUTH = "Basic " + base64.b64encode(b"fixture-user:fixture-password-long-rdte").decode("ascii")


def request(url, payload=None, authenticated=False):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    if authenticated:
        headers["Authorization"] = AUTH
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=14) as response:
            raw = response.read(2 << 20)
            try:
                value = json.loads(raw)
            except ValueError:
                value = {"non_json": True}
            return response.status, value
    except urllib.error.HTTPError as error:
        raw = error.read(2 << 20)
        try:
            value = json.loads(raw)
        except ValueError:
            value = {"non_json": True}
        return error.code, value


def wait_ready():
    for url in (BCE + "/healthz", SEARX + "/"):
        for attempt in range(40):
            try:
                status, _ = request(url)
                if status == 200:
                    break
            except (urllib.error.URLError, OSError):
                pass
            if attempt == 39:
                raise RuntimeError("private service not ready: " + url)
            time.sleep(1)


def must(predicate, message):
    if not predicate:
        raise AssertionError(message)


def call_bce(query, include_web, authenticated=True):
    return request(BCE + "/api/v1/query/execute",
                   {"query": query, "include_web": include_web}, authenticated)


def assert_no_public_route():
    # The Docker internal bridge should have no route to this external canary.
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=1):
            raise AssertionError("unexpected external TCP connection")
    except (OSError, TimeoutError):
        pass
    print("IOC_EGRESS_DENIED_BY_INTERNAL_BRIDGE_PASS")


def main():
    mode = os.environ.get("IOC_TEST_MODE", "normal")
    must(mode in ("normal", "json-disabled", "engines-off"), "unknown fixture test mode")
    wait_ready()
    assert_no_public_route()
    initial = request(STATS)[1]
    must(initial == {"graphql": 0, "engine": 0}, "unexpected pre-query requests")

    unauth, _ = call_bce("ioc-en", False, authenticated=False)
    must(unauth == 401, "BCE authenticated front door bypass")
    must(request(STATS)[1] == initial, "unauthenticated query caused provider work")
    print("IOC_PRIVATE_BCE_AUTH_NO_PROVIDER_EFFECT_PASS")

    caps_code, caps = request(BCE + "/api/v1/capabilities", authenticated=True)
    must(caps_code == 200 and caps.get("mutation") is False
         and caps.get("cpe_write") is False
         and caps.get("searxng_configured") is (mode != "engines-off"),
         "unexpected BCE capabilities/authority")
    code, local = call_bce("ioc-en", False)
    must(code == 200 and local.get("state") == "complete", "local read-only query failed")
    must(local.get("read_only") is True and len(local.get("results", [])) == 1,
         "native Bitmagnet fixture observation missing")
    must(not local.get("external_results"), "external provider invoked without explicit opt-in")
    counters = request(STATS)[1]
    must(counters["graphql"] == 1 and counters["engine"] == 0,
         "ordinary read-only query unexpectedly contacted external engine")
    print("IOC_NATIVE_READONLY_BITMAGNET_NO_SEARXNG_PASS")

    code, combined = call_bce("ioc-th", True)
    must(code == 200 and combined.get("read_only") is True,
         "combined request failed")
    must(len(combined.get("results", [])) == 1, "local graph observation lost")
    must(combined.get("external_upstream_coverage") == "unattested",
         "relay was incorrectly promoted to externally attested")
    if mode == "normal":
        must(combined.get("state") == "complete",
             "internal-only JSON engine not available: " + str(combined.get("failures")))
        hits = combined.get("external_results") or []
        must(len(hits) == 1 and hits[0]["source"] == "searxng"
             and hits[0]["title"] == "IOC SYNTHETIC EXTERNAL ioc-th",
             "native SearXNG JSON engine did not preserve synthetic hit")
        must(request(STATS)[1]["engine"] == 1, "one internal engine request expected")
        print("IOC_BCE_NATIVE_SEARXNG_JSON_EN_TH_NO_EGRESS_PASS")
    else:
        must(combined.get("state") == "partial" and combined.get("failures"),
             "JSON-disabled response silently counted complete")
        must(not combined.get("external_results"),
             "unavailable JSON engine promoted external results")
        must(request(STATS)[1]["engine"] == 0,
             "JSON-disabled SearXNG unexpectedly contacted native mock provider")
        print("IOC_EXTERNAL_UNAVAILABLE_VISIBLE_PARTIAL_ZERO_ENGINE_PASS")

    code, refusal = call_bce("fixture-upstream-error", False)
    must(code == 200 and refusal.get("state") == "failed"
         and len(refusal.get("failures", [])) > 0
         and len(refusal.get("results", [])) == 0,
         "backend HTTP503 was misrepresented as a genuine empty search")
    print("IOC_LOCAL_SOURCE_503_NOT_EMPTY_PASS")

    if mode == "engines-off":
        # In the IOC hold, no external engine may execute; BCE is deliberately
        # not configured to relay external requests. Confirm the native app
        # is independently inert, not merely hidden by the BCE toggle.
        cfg_code, cfg = request(SEARX + "/config")
        must(cfg_code == 200 and isinstance(cfg.get("engines"), list)
             and not cfg["engines"], "native effective engine inventory is not empty")
        for fmt in ("html", "json"):
            status, value = request(SEARX + "/search?q=ioc-engine-off&format=" + fmt)
            must(status in (200, 400, 403), "native engine-off response unhealthy")
            if fmt == "json" and status == 200:
                must(not value.get("results"), "engine-off native search returned hits")
            must(request(STATS)[1]["engine"] == 0,
                 "engine-off state caused a generated provider request")
        print("IOC_NATIVE_EFFECTIVE_ENGINE_OFF_ZERO_PROVIDER_EFFECT_PASS")
        return

    # A direct client of native SearXNG bypasses BCE's include_web toggle.
    # This is intentional red-team evidence, *not* an authorization to access
    # external engines. Both formats contact only the isolated mock provider.
    format_name = "json" if mode == "normal" else "html"
    direct_url = SEARX + "/search?q=ioc-direct&format=" + format_name
    previous = request(STATS)[1]["engine"]
    with urllib.request.urlopen(direct_url, timeout=14) as native:
        must(native.status == 200, "native direct SearXNG search failed")
        body = native.read(1 << 20)
        must(body, "native direct SearXNG response missing")
        if format_name == "json":
            parsed = json.loads(body)
            must(len(parsed.get("results", [])) == 1, "native JSON direct search lost fixture")
    must(request(STATS)[1]["engine"] == previous + 1,
         "SearXNG direct API did not reach mock native engine")
    print("IOC_DIRECT_SEARXNG_" + format_name.upper() + "_BYPASSES_BCE_OPT_OUT_OBSERVED")
    # JSON-disabled SearXNG can still search through its HTML UI. Effective
    # engine disablement / hard app egress must be independently qualified.
    if mode == "json-disabled":
        print("IOC_JSON_DISABLED_STILL_HTML_ENGINE_REACHABLE_H0_HOLD")
    print("IOC_END_TO_END_GENERATED_ONLY_PASS MODE=" + mode
          + " LIVE_CONTENT_SOURCE_REQUESTS=0 PROVIDER_INTERNET_REQUESTS=0")


if __name__ == "__main__":
    main()
