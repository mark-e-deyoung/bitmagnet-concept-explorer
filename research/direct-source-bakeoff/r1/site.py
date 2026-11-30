from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json, hashlib, time, sys
from collections import Counter
counts=Counter()
class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        p=self.path
        counts[p]+=1
        status=200
        if p=="/robots.txt": body="User-agent: *\nDisallow: /blocked\n"
        elif p=="/": body='<a href="/a">A</a><a href="/a">duplicate</a><a href="/b">B</a><a href="/blocked">blocked</a><a href="/retry">retry</a>'
        elif p=="/a": body='<article>gemeinfrei</article><a href="/b">B</a>'
        elif p=="/b": body='<article>สาธารณสมบัติ</article><a href="/a">A</a>'
        elif p=="/retry":
            status=503 if counts[p]==1 else 200
            body="<article>public domain</article>"
        elif p=="/blocked": body="disallowed"
        else: status=404;body="unknown"
        print(json.dumps({"path":p,"status":status,"time":time.monotonic(),"sha256":hashlib.sha256(body.encode()).hexdigest()}),flush=True)
        self.send_response(status)
        self.send_header("Content-Type","text/plain" if p=="/robots.txt" else "text/html; charset=utf-8")
        self.end_headers();self.wfile.write(body.encode())
    def log_message(self,*args): pass
ThreadingHTTPServer(("127.0.0.1",int(sys.argv[1])),Site).serve_forever()
