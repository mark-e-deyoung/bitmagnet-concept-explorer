"""Real SQLite persistent NFC trigram index + source verification. Synthetic research."""
import json,pathlib,sqlite3,sys,tempfile,time
from fixture import DOCS,QUERIES,nfc,oracle,check_fixture
check_fixture()
frozen=json.load(open(sys.argv[1],encoding="utf-8"))
fdocs=[(x["id"],x["body"]) for x in frozen]
fqueries=[("",term,[f"{lang}-{i:03d}" for i in range(200)] if lang else []) for term,lang in [
("public domain","en"),("gemeinfrei","de"),("สาธารณสมบัติ","th"),("著作権","ja"),("公共领域","zh"),("impossible sentinel","")]]
INDEX_SCHEMA = (
    "CREATE TABLE docs(rowid INTEGER PRIMARY KEY,id TEXT UNIQUE NOT NULL,raw TEXT NOT NULL,normalized TEXT NOT NULL)",
    "CREATE VIRTUAL TABLE lex USING fts5(body, tokenize='trigram case_sensitive 1')",
)

def create(db):
    db.executescript("; ".join(INDEX_SCHEMA) + ";")

def create_in_transaction(db):
    if not db.in_transaction:
        raise ValueError("initialization_transaction_required")
    for statement in INDEX_SCHEMA:
        db.execute(statement)
def put(db,i,t):
    cur=db.execute("INSERT INTO docs(id,raw,normalized) VALUES(?,?,?)",(i,t,nfc(t)))
    db.execute("INSERT INTO lex(rowid,body) VALUES(?,?)",(cur.lastrowid,nfc(t)))
def drop(db,i):
    rid=db.execute("SELECT rowid FROM docs WHERE id=?",(i,)).fetchone()[0]
    db.execute("DELETE FROM lex WHERE rowid=?",(rid,))
    db.execute("DELETE FROM docs WHERE rowid=?",(rid,))
def audit(db,expected):
    assert db.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
    db.execute("INSERT INTO lex(lex) VALUES('integrity-check')")
    docs=db.execute("SELECT rowid,id,raw,normalized FROM docs ORDER BY rowid").fetchall()
    assert sorted((i,t) for _,i,t,_ in docs)==sorted(expected)
    assert all(n==nfc(t) for _,_,t,n in docs)
    assert db.execute("SELECT rowid,body FROM lex ORDER BY rowid").fetchall()==[(r,n) for r,_,_,n in docs]
def find(db,term):
    q=nfc(term)
    if not q: raise ValueError("empty query")
    if len(q)<3:
        rows=db.execute("SELECT id,normalized FROM docs WHERE instr(normalized,?)>0",(q,)).fetchall(); mode="short-scan"
    else:
        literal='"'+q.replace('"','""')+'"'
        rows=db.execute("SELECT docs.id,docs.normalized FROM lex JOIN docs ON docs.rowid=lex.rowid WHERE lex MATCH ?",(literal,)).fetchall();mode="trigram"
    assert len(rows)==len({i for i,_ in rows})
    return sorted(i for i,t in rows if q in t),mode,len(rows)
def run(name,docs,queries,root):
    path=root/(name+".sqlite")
    db=sqlite3.connect(path);create(db)
    start=time.perf_counter_ns()
    with db:
        for i,t in docs: put(db,i,t)
    build_us=(time.perf_counter_ns()-start)//1000
    audit(db,docs);db.commit()
    for locale,term,want in queries:
        assert oracle(docs,term)==sorted(want),(name,term)
        start=time.perf_counter_ns();hits,mode,candidates=find(db,term);us=(time.perf_counter_ns()-start)//1000
        assert hits==sorted(want),(name,term,hits,want)
        print(json.dumps({"cohort":name,"query":term,"mode":mode,"expected":len(want),"hits":len(hits),"candidates":candidates,"exact":True,"search_us":us},ensure_ascii=False),flush=True)
    try: find(db,"")
    except ValueError: pass
    else: raise AssertionError("empty query admitted")
    old=docs[0][0]; replaced=docs[1][0]
    with db:
        drop(db,old);drop(db,replaced);put(db,replaced,"unique replacement marker")
    updated=[(i,t) for i,t in docs if i not in (old,replaced)]+[(replaced,"unique replacement marker")]
    try:
        with db:
            put(db,"rollback-only","rollback marker")
            raise RuntimeError("intentional rollback")
    except RuntimeError: pass
    audit(db,updated);db.commit()
    assert find(db,"rollback marker")[0]==[]
    assert find(db,"unique replacement marker")[0]==[replaced]
    db.close()
    db=sqlite3.connect(path);audit(db,updated);db.commit()
    backup=root/(name+".backup.sqlite")
    dest=sqlite3.connect(backup);db.backup(dest);dest.close();db.close()
    dest=sqlite3.connect(backup);audit(dest,updated);dest.commit()
    for _,term,_ in queries: assert find(dest,term)[0]==oracle(updated,term)
    assert find(dest,"unique replacement marker")[0]==[replaced]
    assert find(dest,"rollback marker")[0]==[]
    dest.close()
    print(json.dumps({"cohort":name,"documents":len(docs),"build_us":build_us,"db_bytes":path.stat().st_size,"backup_bytes":backup.stat().st_size,"lifecycle":"PASS","empty_refusal":"PASS"}))
print(json.dumps({"sqlite":sqlite3.sqlite_version,"normalization":"NFC"}))
with tempfile.TemporaryDirectory() as d:
    root=pathlib.Path(d)
    run("frozen-r4",fdocs,fqueries,root)
    run("authored",DOCS,QUERIES,root)
