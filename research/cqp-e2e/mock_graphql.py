"""Synthetic Bitmagnet v0.10.1-shaped GraphQL search transport, READ-ONLY."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import json

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if urlsplit(self.path).path != "/graphql":
            self.send_data(404,{"error":"not-found"});return
        try:
            length=int(self.headers.get("Content-Length","0"))
            if length<1 or length>32768: raise ValueError("bad length")
            body=json.loads(self.rfile.read(length))
            vars=body["variables"]["input"]
            q=vars.get("queryString","")
            if not isinstance(q,str) or not (1<=len(q)<=160):raise ValueError("bad query")
            print("GRAPHQL_FIXTURE_REQUEST size="+str(len(q)),flush=True)
        except (ValueError,KeyError,TypeError,json.JSONDecodeError):
            self.send_data(422,{"error":"synthetic-invalid"});return
        if q=="simulate 503":
            self.send_data(503,{"error":"synthetic-upstream-refusal"});return
        if q=="simulate malformed 200":
            self.send_data(200,{"data":{"torrentContent":{"search":{"not_items":[]}}}});return
        if q=="fictional no result":
            items=[]
        else:
            items=[{"title":"CQP SYNTHETIC METADATA: "+q,
                    "contentType":"movie", "seeders":3, "leechers":0,
                    "languages":[{"id":"en","name":"English"}],
                    "torrent":{"infoHash":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","name":"RAW PRIVATE SYNTHETIC NAME","size":123456},
                    "content":None}]
        self.send_data(200,{"data":{"torrentContent":{"search":{"hasNextPage":False,"items":items}}}})

    def do_GET(self):
        if self.path=="/healthz":self.send_data(200,{"status":"ok"})
        else:self.send_data(405,{"error":"only GraphQL POST"})

    def send_data(self,status,obj):
        data=json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers();self.wfile.write(data)

    def log_message(self,*args):pass

if __name__=="__main__":ThreadingHTTPServer(("0.0.0.0",8091),Handler).serve_forever()
