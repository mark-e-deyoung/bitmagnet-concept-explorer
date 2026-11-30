"""Hermetic upstream HTTP echo. Captures only allowlisted headers, never raw terms."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

observed = []
lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == "/witness":
            with lock:
                records = list(observed)
            self.reply(200, {"records": records})
            return
        if u.path != "/search":
            self.reply(404, {"error": "not found"})
            return
        terms = parse_qs(u.query, keep_blank_values=True).get("q", [])
        if len(terms) != 1 or not 1 <= len(terms[0]) <= 120:
            self.reply(422, {"error": "invalid synthetic term"})
            return
        term = terms[0]
        # Header telemetry is a bounded public synthetic observation, not an
        # independent TLS/client fingerprint or a live provider detector score.
        record = {
            "method": "GET",
            "http_version": self.request_version,
            "user_agent": self.headers.get("User-Agent", "")[:220],
            "accept": self.headers.get("Accept", "")[:120],
            "accept_language": self.headers.get("Accept-Language", "")[:120],
            "sec_fetch_mode": self.headers.get("Sec-Fetch-Mode", "")[:120],
            "referer_present": bool(self.headers.get("Referer")),
            "cookie_present": bool(self.headers.get("Cookie")),
            "authorization_present": bool(self.headers.get("Authorization")),
            "forwarded_identity_present": bool(
                self.headers.get("X-Forwarded-For") or self.headers.get("X-Real-IP")
            ),
            "synthetic_query_length": len(term),
        }
        with lock:
            observed.append(record)
        print("WIRE_WITNESS " + json.dumps(record, sort_keys=True), flush=True)
        self.reply(200, {
            "results": [{
                "url": "http://wire-echo:8093/doc/synthetic-only",
                "title": "SYNTHETIC WIRE " + term,
                "content": "No public provider or private search index involved",
            }]
        })

    def reply(self, status, data):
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
    ThreadingHTTPServer(("0.0.0.0", 8093), Handler).serve_forever()
