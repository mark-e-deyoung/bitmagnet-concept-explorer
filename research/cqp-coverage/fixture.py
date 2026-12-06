"""Owned, read-only synthetic engine fixture. No external traffic or indexed content."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import threading
from urllib.parse import urlsplit,parse_qs

# Frozen source-level outcomes. Same URL for duplicate case; no real URI.
CASES={
    "both-hit":("hit","hit"),
    "mixed-empty":("hit","empty"),
    "both-empty":("empty","empty"),
    "mixed-503":("hit","503"),
    "mixed-malformed":("hit","malformed"),
    "both-failed":("503","503"),
    "duplicate":("shared","shared"),
    "selected-only":("hit","hit"),
}
receipts=[]
lock=threading.Lock()

class Handler(BaseHTTPRequestHandler):
    def send(self,status,data):
        raw=json.dumps(data,ensure_ascii=False,separators=(",",":")).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        u=urlsplit(self.path)
        q=parse_qs(u.query)
        if u.path=="/healthz":
            return self.send(200,{"ok":True})
        if u.path=="/receipts":
            case=q.get("case",[""])[0]
            with lock:
                rows=[r for r in receipts if r["case"]==case]
            return self.send(200,rows)
        engine=u.path.removeprefix("/")
        case=q.get("q",[""])[0]
        if engine not in ("alpha","beta") or case not in CASES:
            return self.send(422,{"error":"unrecognized synthetic input"})
        outcome=CASES[case][0 if engine=="alpha" else 1]
        row={"case":case,"engine":engine,"outcome":outcome}
        with lock:
            receipts.append(row)
        print(json.dumps(row),flush=True)
        if outcome=="503":
            return self.send(503,{"error":"intentional fixture refusal"})
        if outcome=="malformed":
            return self.send(200,{"unexpected":[]})
        if outcome=="empty":
            return self.send(200,{"results":[]})
        ident="shared" if outcome=="shared" else engine
        return self.send(200,{"results":[{"url":"http://fixture-coverage:8090/detail/"+ident,
            "title":"SYNTHETIC "+ident,"content":"Fixture observation only"}]})
    def log_message(self,*args): pass

ThreadingHTTPServer(("0.0.0.0",8090),Handler).serve_forever()
