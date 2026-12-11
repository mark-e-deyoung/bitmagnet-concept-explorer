#!/usr/bin/env python3
"""Generated-only private-network mock: Bitmagnet GraphQL + one SearXNG JSON engine.

No real corpus, peer, provider, account or Internet request exists in this fixture.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit, quote
from threading import Lock
import json

COUNTS = {"graphql": 0, "engine": 0}
MUTEX = Lock()


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, value):
        raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        uri = urlsplit(self.path)
        if uri.path == "/stats":
            with MUTEX:
                snap = dict(COUNTS)
            self.send_json(200, snap)
            return
        if uri.path != "/engine":
            self.send_json(404, {"error": "fixture-path-not-found"})
            return
        with MUTEX:
            COUNTS["engine"] += 1
        query = parse_qs(uri.query).get("q", [""])[0]
        if not query or len(query) > 160:
            self.send_json(422, {"error": "bounded-query"})
        elif query == "fixture-upstream-error":
            self.send_json(503, {"error": "generated-upstream-503"})
        elif query == "fixture-no-result":
            self.send_json(200, {"results": []})
        else:
            self.send_json(200, {"results": [{
                "title": "IOC SYNTHETIC EXTERNAL " + query,
                "url": "https://example.invalid/synthetic/" + quote(query, safe=""),
                "content": "Generated metadata from internal fixture only",
            }]})

    def do_POST(self):
        if urlsplit(self.path).path != "/graphql":
            self.send_json(405, {"error": "only-graphql-post"})
            return
        with MUTEX:
            COUNTS["graphql"] += 1
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not (1 <= n <= 32768):
                raise ValueError("unbounded-request")
            obj = json.loads(self.rfile.read(n))
            q = obj["variables"]["input"]["queryString"]
            if not isinstance(q, str) or not (1 <= len(q) <= 160):
                raise ValueError("invalid-query")
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            self.send_json(422, {"error": "invalid-synthetic-graphql"})
            return
        if q == "fixture-upstream-error":
            self.send_json(503, {"error": "synthetic-graphql-outage"})
            return
        items = []
        if q != "fixture-no-result":
            items = [{
                "title": "IOC SYNTHETIC LOCAL " + q,
                "contentType": "book",
                "seeders": 2,
                "leechers": 0,
                "languages": [{"id": "en", "name": "English"}],
                "torrent": {
                    "infoHash": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    "name": "PUBLIC-GENERATED-NO-REAL-TORRENT",
                    "size": 1,
                },
                "content": None,
            }]
        self.send_json(200, {
            "data": {"torrentContent": {"search": {"hasNextPage": False, "items": items}}}
        })

    def log_message(self, fmt, *args):
        # Never log query text or raw provider payloads.
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8091), Handler).serve_forever()
