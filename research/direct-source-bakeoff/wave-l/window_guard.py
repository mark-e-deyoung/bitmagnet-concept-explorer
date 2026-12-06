"""Wave L: actual Wave K loopback native OAI and SQLite gap counterexample.
Single-writer guard candidate only: no production client or universal OAI claims.
"""
import datetime as dt
import json,pathlib,runpy,tempfile,threading
from http.server import ThreadingHTTPServer
K=runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1]/"wave-k"/"oai_pmh.py"))
S=K["S"]
connect,init,stage,publish,snapshot,check,identify,Rejected=map(K.__getitem__,
    ("connect","init","stage","publish","snapshot","check","identify","Rejected"))
D1,D2,D3,D4,D5=map(K.__getitem__,("D1","D2","D3","D4","D5"))
A,B,C,D,E=map(K.__getitem__,("A","B","C","D","E"))
def event(name,**kw): print(json.dumps({"case":name,**kw}),flush=True)
def fetch(base,mode,start,end):
    S.mode=mode;S.calls=[]
    return stage(base,start,end)[0]
def guarded(db,staged,start,end):
    # Single writer only. Bind to the requested completed inclusive window.
    # Preserve Wave K transaction; genesis completeness remains a separate gate.
    start_date,end_date=K["date"](start),K["date"](end)
    old=K["date"](snapshot(db)[2])
    if start_date>end_date: raise Rejected("window_order")
    if start_date>old+dt.timedelta(days=1): raise Rejected("uncovered_window_gap")
    if any(not start_date<=K["date"](stamp)<=end_date for stamp,_ in staged.values()):
        raise Rejected("out_of_window")
    publish(db,staged,end)
def must_reject(db,fn,reason):
    before=snapshot(db)
    try: fn()
    except Rejected as e: assert str(e)==reason,(str(e),reason)
    else: raise AssertionError("admitted "+reason)
    assert snapshot(db)==before
    check(db,before[0],before[2])
def run(base,tmp):
    initial={key:value for key,_,value in K["INITIAL"]}
    identify(base)
    # Red team exact unchanged Wave K: a successful later window can leap over
    # an unharvested interval. This is a coverage counterexample, not an OAI defect.
    db=connect(tmp/"red.sqlite");init(db)
    publish(db,fetch(base,"initial",D1,D1),D1);check(db,initial,D1)
    late=fetch(base,"later",D4,D4)
    publish(db,late,D4)
    assert snapshot(db)[2]==D4 and B in snapshot(db)[0] and C not in snapshot(db)[0]
    event("unguarded_skip",outcome="counterexample_reproduced",watermark=D4,
          missing_day_range=[D2,D3],stale_deleted_record=True,missed_insert=True)
    db.close()
    # Blue team isolated guard, same native acquisition and publication functions.
    path=tmp/"blue.sqlite"
    db=connect(path);init(db)
    guarded(db,fetch(base,"initial",D1,D1),D1,D1);check(db,initial,D1)
    must_reject(db,lambda:guarded(db,fetch(base,"later",D4,D4),D4,D4),"uncovered_window_gap")
    event("guarded_skip",outcome="rejected",watermark=D1)
    S.expired_once=False
    truth={A:"new Café",C:"new 著作権",E:"unchanged sentinel"}
    guarded(db,fetch(base,"delta",D2,D3),D2,D3);check(db,truth,D3)
    assert db.execute("SELECT id FROM versions WHERE deleted=1 ORDER BY id").fetchall()==[(B,),(D,)]
    event("gap_recovery",outcome="pass",watermark=D3,requests=len(S.calls))
    # A conflict after a real earlier row update must roll back that row, index,
    # ledger and watermark together. Extend owned fixture pages in this harness.
    K["PAGES"]["multi_conflict"]=[[(E,D3,"rollback-only marker"),(A,D2,"same-day conflict")]]
    rows=fetch(base,"multi_conflict",D2,D3)
    assert list(rows)==[E,A]
    must_reject(db,lambda:guarded(db,rows,D2,D3),"same_day_conflict")
    assert K["find"](db,"rollback-only marker")[0]==[]
    event("multi_event_rollback",outcome="rejected_atomically")
    guarded(db,fetch(base,"overlap",D2,D3),D2,D3);check(db,truth,D3)
    event("overlap",outcome="pass")
    guarded(db,fetch(base,"later",D4,D4),D4,D4);truth[D]="later resurrect 公共领域"
    check(db,truth,D4);event("contiguous_successor",outcome="pass")
    guarded(db,fetch(base,"empty",D5,D5),D5,D5);check(db,truth,D5)
    event("genuine_empty_window",outcome="pass",watermark=D5)
    must_reject(db,lambda:guarded(db,{},D5,D4),"window_order")
    must_reject(db,lambda:guarded(db,{E:(D1,"invalid")},D4,D5),"out_of_window")
    event("invalid_window",outcome="two_rejections")
    before=snapshot(db);db.close();db=connect(path)
    assert snapshot(db)==before;check(db,truth,D5);db.close()
    event("reopen",outcome="pass")
    print(json.dumps({"WAVE_L_WINDOW_PASS":1,"counterexamples":1,"positive":6,"negative":4,
        "scope":"owned loopback day profile single writer; no genesis completeness, crash or live feed qualification"}))
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        server=ThreadingHTTPServer(("127.0.0.1",0),K["Server"])
        S.base="http://127.0.0.1:"+str(server.server_port)+"/oai"
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try: run(S.base,pathlib.Path(d))
        finally: server.shutdown();server.server_close();worker.join(5)
