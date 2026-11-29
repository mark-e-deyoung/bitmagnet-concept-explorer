"""Synthetic, offline BCE-like read-only search endpoint; no real indexed data."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit, parse_qs

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == "/healthz":
            self.send_payload(200, {"status": "ok", "mode": "synthetic-offline"})
            return
        if u.path != "/search":
            self.send_payload(404, {"error": "not found"})
            return
        args = parse_qs(u.query, keep_blank_values=True)
        query = args.get("q", [])
        if len(query) != 1 or not (1 <= len(query[0]) <= 160) or "\n" in query[0]:
            self.send_payload(422, {"error": "invalid query"})
            return
        term = query[0]
        print("CQP_MOCK_REQUEST path=/search method=GET query_chars=" + str(len(term)), flush=True)
        if term == "simulate-503":
            self.send_payload(503, {"error": "intentional fixture refusal"})
            return
        if term == "fixture-no-result":
            self.send_payload(200, {"results": []})
            return
        if term == "fixture-malformed-200":
            self.send_payload(200, {"unexpected": []})
            return
        self.send_payload(200, {"results": [{
            "url": "http://mock-bce:8090/detail/synthetic-item-1",
            "title": "CQP SYNTHETIC LOCAL: " + term,
            "content": "Synthetic Bitmagnet-like read-only candidate. No real infohash or policy assertion."
        }]})

    def do_POST(self):
        self.send_payload(405, {"error": "read-only"})

    def send_payload(self, status, data):
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        pass

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
