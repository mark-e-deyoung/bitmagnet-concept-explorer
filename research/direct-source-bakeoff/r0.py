#!/usr/bin/env python3
"""Public synthetic index/extraction smoke benchmark; no external sources."""
import hashlib, json, pathlib, sqlite3, tempfile, time, platform, resource, statistics
from html.parser import HTMLParser
import trafilatura

class Baseline(HTMLParser):
    def __init__(self):
        super().__init__(); self.depth=0; self.parts=[]
    def handle_starttag(self, tag, attrs):
        if tag == "article": self.depth += 1
    def handle_endtag(self, tag):
        if tag == "article": self.depth -= 1
    def handle_data(self, data):
        if self.depth: self.parts.append(data)

def extract(html):
    p=Baseline(); p.feed(html); return " ".join(p.parts)

def elapsed(fn):
    t=time.perf_counter(); result=fn(); return result, round((time.perf_counter()-t)*1000,3)

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def main():
    samples=[("en","public domain","This archive contains public domain books and freely reusable historical records."),
             ("de","gemeinfrei","Dieses Archiv enthält gemeinfrei veröffentlichte Bücher und historische Dokumente."),
             ("th","สาธารณสมบัติ","หอจดหมายเหตุนี้มีหนังสือที่เป็นสาธารณสมบัติและเอกสารประวัติศาสตร์"),
             ("ja","著作権","この資料館には著作権に関する歴史資料があります。"),
             ("zh","公共领域","这个档案馆包含公共领域的历史文献。")]
    docs=[(i,lang,term,body+f" record{i:05d}") for i,(lang,term,body) in enumerate(samples*200)]
    htmls=[f'<html lang="{lang}"><head><title>Archive</title></head><body><nav>irrelevant menu</nav><article><p>{body}</p></article><footer>irrelevant footer</footer></body></html>' for _,lang,_,body in docs[:100]]
    report={"schema":"direct-source-r0","python":platform.python_version(),"sqlite":sqlite3.sqlite_version,"trafilatura":trafilatura.__version__,"corpus_sha256":digest(docs),"documents":len(docs),"extraction":{},"indexes":{}}
    for name,fn in [("article_oracle_baseline",extract),("trafilatura",trafilatura.extract)]:
        vals,ms=elapsed(lambda:[fn(h) or "" for h in htmls])
        report["extraction"][name]={"ms":ms,"exact_body":sum(v.strip()==d[3] for v,d in zip(vals,docs)),"body_present":sum(d[3] in v for v,d in zip(vals,docs)),"boilerplate_leak":sum("irrelevant" in v for v in vals),"n":len(vals)}
    with tempfile.TemporaryDirectory() as tmp:
        for tokenizer in ["unicode61","trigram"]:
            db=pathlib.Path(tmp)/f"{tokenizer}.db"
            c=sqlite3.connect(db)
            c.execute(f"CREATE VIRTUAL TABLE docs USING fts5(body, tokenize='{tokenizer}')")
            _,ms=elapsed(lambda:c.executemany("INSERT INTO docs(rowid,body) VALUES(?,?)",[(i+1,body) for i,_,_,body in docs]))
            c.commit()
            queries=[]
            for lang,term,_ in samples:
                times=[]; ids=[]
                for rep in range(15):
                    result,t=elapsed(lambda:list(c.execute("SELECT rowid FROM docs WHERE docs MATCH ?",('"' + term + '"',))))
                    times.append(t); ids=[r[0] for r in result]
                expected={i+1 for i,l,_,_ in docs if l==lang}; hits=len(set(ids)&expected)
                queries.append({"locale":lang,"returned":len(ids),"relevant":hits,"expected":len(expected),"recall":hits/len(expected),"precision":hits/len(ids) if ids else None,"median_ms":statistics.median(times)})
            c.execute("DELETE FROM docs WHERE rowid=1")
            c.execute("INSERT INTO docs(rowid,body) VALUES(?,?)",(1,"replacement sentinel"))
            c.commit(); c.close()
            c=sqlite3.connect(db); assert c.execute("SELECT body FROM docs WHERE rowid=1").fetchone()[0]=="replacement sentinel"
            backup=sqlite3.connect(pathlib.Path(tmp)/f"{tokenizer}.backup")
            _,backup_ms=elapsed(lambda:c.backup(backup))
            assert backup.execute("SELECT count(*) FROM docs").fetchone()==(len(docs),)
            backup.close();c.close()
            report["indexes"][tokenizer]={"insert_ms_excluding_commit":ms,"bytes":db.stat().st_size,"queries":queries,"update_restart_backup_verified":True,"backup_ms":backup_ms}
    report["process_peak_rss_kib"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True))
if __name__=="__main__": main()
