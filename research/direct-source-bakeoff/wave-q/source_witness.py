"""Owned OAI-PMH TLS source-witness integration with existing K/N routines.

The Q6 HTTPS pattern uses an explicitly configured disposable certificate and
native hostname/trust verification; use K's existing parser, continuation logic,
and N's publication. Two observation planes in one fixture are not independent
publishers, transferable signatures, or authorization of external sources.
"""
import base64
import hashlib
import http.client
import json
import pathlib
import runpy
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import ThreadingHTTPServer

N = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] / "wave-n" / "durable_window.py"))
K, S = N["K"], N["S"]
D1, D2, D3 = (N[k] for k in ("D1", "D2", "D3"))
A, B, C, D = (N[k] for k in "ABCD")
Rejected = N["Rejected"]


def emit(case, **kw):
    print(json.dumps({"case": case, **kw}, ensure_ascii=False), flush=True)


def must(ok, why):
    if not ok:
        raise Rejected(why)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def generate(root, name):
    cert, key = root / (name + ".pem"), root / (name + ".key")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                    "-keyout", str(key), "-out", str(cert)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    return cert, key


def run(root, output):
    cert, key = generate(root, "fixture-source")
    other, _ = generate(root, "untrusted-source")
    pin = digest(ssl.PEM_cert_to_DER_cert(cert.read_text()))
    source_trace, client_trace = [], []
    mode = {"response": "normal"}

    class WitnessServer(K["Server"]):
        def send(self, body, status=200):
            if mode["response"] == "redirect":
                status = 302
            source_trace.append({"target": self.path, "status": status, "body_sha256": digest(body)})
            if mode["response"] == "wrong-media":
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                super().send(body, status)

    server = ThreadingHTTPServer(("127.0.0.1", 0), WitnessServer)
    serverctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    serverctx.minimum_version = ssl.TLSVersion.TLSv1_2
    serverctx.load_cert_chain(cert, key)
    server.socket = serverctx.wrap_socket(server.socket, server_side=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = "https://localhost:" + str(server.server_port) + "/oai"
    S.base = base
    context = ssl.create_default_context(cafile=str(cert))
    context.minimum_version = ssl.TLSVersion.TLSv1_2

    def request(expected_base, params, *, ctx=context, expected_pin=pin, host="localhost"):
        must(expected_base == base, "source_scope")
        target = "/oai?" + urllib.parse.urlencode(params)
        con = http.client.HTTPSConnection(host, server.server_port, context=ctx, timeout=4)
        try:
            con.connect()
            tls = con.sock.version()
            observed = digest(con.sock.getpeercert(binary_form=True))
            must(observed == expected_pin, "source_peer_pin")
            con.request("GET", target)
            response = con.getresponse()
            must(response.status == 200, "source_http_status")
            must(response.getheader("Content-Type") == "text/xml; charset=utf-8", "source_media_type")
            raw = response.read(65537)
            must(len(raw) <= 65536, "source_body_bound")
            client_trace.append({"target": target, "status": response.status,
                                 "body_sha256": digest(raw), "peer_sha256": observed,
                                 "tls": tls, "body_b64": base64.b64encode(raw).decode("ascii")})
            return K["parse_response"](raw, expected_base, params)
        finally:
            con.close()

    def verify(client, source):
        must(0 < len(client) <= 8 and len(client) == len(source), "witness_count")
        for a, b in zip(client, source, strict=True):
            raw = base64.b64decode(a["body_b64"], validate=True)
            must(len(raw) <= 65536 and digest(raw) == a["body_sha256"], "witness_body")
            must(a["peer_sha256"] == pin and a["tls"] in ("TLSv1.2", "TLSv1.3"), "witness_peer")
            must({k: a[k] for k in ("target", "status", "body_sha256")} == b, "witness_binding")
        return True

    def reset():
        source_trace.clear()
        client_trace.clear()
        S.calls = []

    def refused(name, fn, reason=None, request_sent=False):
        prior = len(source_trace)
        try:
            fn()
        except Rejected as exc:
            assert reason == str(exc), (name, reason, str(exc))
        except ssl.SSLCertVerificationError:
            assert reason is None, name
        else:
            raise AssertionError("unexpected acceptance: " + name)
        assert len(source_trace) == prior + int(request_sent), name
        emit(name, verdict="EXPECTED_REFUSAL")

    original_request = N["stage"].__globals__["request"]
    N["stage"].__globals__["request"] = request
    db = N["connect"](root / "witness.sqlite")
    try:
        N["setup"](db)
        N["identify"](base)
        assert verify(client_trace, source_trace)
        identify_trace = {"client": list(client_trace), "source": list(source_trace)}
        reset()
        initial = N["fetch"]("initial", D1, D1, "initial")
        assert verify(client_trace, source_trace)
        assert N["apply_window"](db, "initial", N["remember"](db, initial)) == "applied"
        N["check"](db, N["INITIAL"], D1)
        initial_trace = {"capture": initial, "client": list(client_trace), "source": list(source_trace)}
        reset()
        delta = N["fetch"]("delta", D2, D3, "delta")
        assert verify(client_trace, source_trace)
        assert len(client_trace) == 4 and len(S.calls) == 4
        expected = {A: (D2, "new Café"), B: (D2, None),
                    C: (D3, "new 著作権"), D: (D3, None)}
        assert {k: (stamp, title) for k, stamp, title in delta["rows"]} == expected
        assert N["apply_window"](db, "delta", N["remember"](db, delta)) == "applied"
        N["check"](db, N["DELTA"], D3)
        delta_trace = {"capture": delta, "client": list(client_trace), "source": list(source_trace)}
        emit("authenticated_owned_capture_to_index", verdict="PASS", requests=4,
             pages=2, restarts=1, rows=4, explicit_tombstones=2,
             tls=client_trace[0]["tls"], fixture_peer_sha256=pin,
             external_source_verified=False)

        # A local observation cannot be silently re-labelled or substituted.
        cases = [
            ("missing_witness", client_trace[:-1], source_trace, "witness_count"),
            ("reordered_witness", list(reversed(client_trace)), source_trace, "witness_binding"),
            ("wrong_witness_peer", [dict(client_trace[0], peer_sha256="0"*64)] + client_trace[1:],
             source_trace, "witness_peer"),
            ("changed_witness_body", [dict(client_trace[0], body_b64="e30=")] + client_trace[1:],
             source_trace, "witness_body"),
            ("wrong_source_request", client_trace, [dict(source_trace[0], target="/wrong")] + source_trace[1:],
             "witness_binding"),
        ]
        for name, a, b, reason in cases:
            refused(name, lambda a=a,b=b: verify(a,b), reason)
        reset()
        initial_request = {"verb": "Identify"}
        refused("untrusted_certificate", lambda: request(base, initial_request,
                ctx=ssl.create_default_context(cafile=str(other))))
        refused("wrong_hostname", lambda: request(base, initial_request, host="127.0.0.1"))
        refused("wrong_peer_pin", lambda: request(base, initial_request, expected_pin="0"*64), "source_peer_pin")
        refused("wrong_source_scope", lambda: request("https://localhost:1/oai", initial_request), "source_scope")
        mode["response"] = "redirect"
        refused("redirect", lambda: request(base, initial_request), "source_http_status", True)
        mode["response"] = "wrong-media"
        refused("wrong_media", lambda: request(base, initial_request), "source_media_type", True)
        mode["response"] = "normal"
        reset()
        before = N["state"](db)
        S.mode = "mid_empty"
        try:
            N["stage"](base, D2, D3)
        except Rejected as exc:
            assert str(exc) == "noRecordsMatch"
        else:
            raise AssertionError("failed continuation accepted")
        assert N["state"](db) == before and verify(client_trace, source_trace)
        emit("authenticated_failed_continuation", verdict="EXPECTED_REFUSAL", published=False)
        # Generated XML and public certificate digest only; private key stays temporary.
        output.write_text(json.dumps({"scope": "owned_generated_tls_fixture_only",
            "source_endpoint": base, "configured_peer_sha256": pin,
            "identify": identify_trace, "initial": initial_trace, "delta": delta_trace,
            "external_publisher_verified": False, "independent_publisher_count": "UNKNOWN"},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        emit("wave_q_witness", verdict="PASS", external_provider=False,
             witness_refusals=len(cases), transport_refusals=6, failed_continuation_refused=True,
             transcript_sha256=digest(output.read_bytes()))
    finally:
        N["stage"].__globals__["request"] = original_request
        db.close()
        server.shutdown()
        server.server_close()
        worker.join(5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(pathlib.Path(tmp), pathlib.Path(sys.argv[2]))
