"""Synthetic-only cursor/index transaction experiment, not a production feed client.
Reuse exact Wave H native index functions. Verify process-crash/replay and oracle IDs.
Source-provided digests are integrity claims, not source authentication.
"""
import copy
import hashlib
import json
import multiprocessing as mp
import pathlib
import runpy
import signal
import sqlite3
import sys
import tempfile
import time

wave_h = pathlib.Path(__file__).resolve().parents[1] / "wave-h"
sys.path.insert(0, str(wave_h))
donor = runpy.run_path(str(wave_h / "sqlite_lifecycle.py"))
create, put, drop, audit, find, oracle = (donor[k] for k in ("create","put","drop","audit","find","oracle"))
assert len(donor["fdocs"]) == 1000
assert len(donor["fqueries"]) == 6

class Reject(ValueError):
    pass

def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",",":")).encode("utf-8")).hexdigest()

def corpus_digest(records):
    return digest(sorted(records.items()))

def connect(path):
    db = sqlite3.connect(path, timeout=2)
    assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA wal_autocheckpoint=0")
    return db

def records(db):
    return dict(db.execute("SELECT id,raw FROM docs").fetchall())

def checkpoint(db):
    return db.execute("SELECT seq,digest FROM checkpoint WHERE singleton=1").fetchone()

def page_for(truth, seq, operations):
    # Independent in-memory source oracle, not the SQLite implementation.
    target = dict(truth)
    for op, key, value in operations:
        if op == "put":
            target[key] = value
        elif op == "delete":
            del target[key]
        else:
            raise AssertionError("bad authored operation")
    return dict(seq=seq, base=corpus_digest(truth), target=corpus_digest(target),
                operations=operations), target

def apply_page(db, page, witness=None, crash_mode=None):
    """Research contract: cursor and index must commit together, or not at all."""
    db.execute("BEGIN IMMEDIATE")
    try:
        if not isinstance(page,dict) or set(page) != {"seq","base","target","operations"}:
            raise Reject("page_shape")
        seq, base_hash, target_hash, ops = (page[k] for k in ("seq","base","target","operations"))
        if type(seq) is not int or seq < 1 or not isinstance(ops,list) or not 1 <= len(ops) <= 128:
            raise Reject("sequence_or_bound")
        current_seq, current_digest = checkpoint(db)
        packet_hash = digest(page)
        if seq <= current_seq:
            previous = db.execute("SELECT packet FROM receipts WHERE seq=?", (seq,)).fetchone()
            if previous != (packet_hash,):
                raise Reject("conflicting_replay")
            db.rollback()
            return "duplicate"
        if seq != current_seq + 1 or base_hash != current_digest:
            raise Reject("gap_or_base_drift")
        keys = set()
        for item in ops:
            if not isinstance(item,(tuple,list)) or len(item) != 3:
                raise Reject("operation_shape")
            op, key, value = item
            if not isinstance(key,str) or not key or len(key)>128 or key in keys:
                raise Reject("operation_identity")
            keys.add(key)
            exists = db.execute("SELECT 1 FROM docs WHERE id=?", (key,)).fetchone() is not None
            if op == "delete" and value is None and exists:
                drop(db,key)
            elif op == "put" and isinstance(value,str) and 0 < len(value) <= 8192:
                if exists:
                    drop(db,key)
                put(db,key,value)
            else:
                raise Reject("invalid_operation")
        if corpus_digest(records(db)) != target_hash:
            raise Reject("target_drift")
        db.execute("UPDATE checkpoint SET seq=?,digest=? WHERE singleton=1",(seq,target_hash))
        db.execute("INSERT INTO receipts(seq,packet) VALUES(?,?)",(seq,packet_hash))
        if crash_mode == "before":
            witness.send(("before", db.in_transaction, checkpoint(db)))
            while True: time.sleep(1)
        db.commit()
        if crash_mode == "after":
            witness.send(("after", db.in_transaction, checkpoint(db)))
            while True: time.sleep(1)
        return "applied"
    except BaseException:
        db.rollback()
        raise

def verify(db, truth, seq, markers):
    assert checkpoint(db) == (seq, corpus_digest(truth))
    assert db.execute("SELECT seq FROM receipts ORDER BY seq").fetchall() == [(i,) for i in range(1,seq+1)]
    audit(db, list(truth.items()))
    db.commit()
    for _, term, _ in donor["fqueries"]:
        assert find(db,term)[0] == oracle(list(truth.items()),term)
    for term in markers:
        assert find(db,term)[0] == oracle(list(truth.items()),term)

def crash_worker(path,page,mode,tx):
    db = connect(path)
    db.execute("PRAGMA cache_size=10")
    apply_page(db,page,tx,mode)

def kill_at(path,page,mode,prior_truth,prior_seq):
    ctx = mp.get_context("fork")
    rx, tx = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=crash_worker,args=(path,page,mode,tx))
    proc.start()
    tx.close()
    try:
        assert rx.poll(15), (mode,"writer witness timeout")
        received = rx.recv()
        assert received == (mode,mode=="before",(page["seq"],page["target"])), received
        assert proc.is_alive()
        # A separate read connection must see the old or the committed whole state.
        reader = sqlite3.connect(path,timeout=2)
        try:
            expected_digest = corpus_digest(prior_truth) if mode=="before" else page["target"]
            expected_seq = prior_seq if mode=="before" else page["seq"]
            assert checkpoint(reader) == (expected_seq,expected_digest)
            assert corpus_digest(records(reader)) == expected_digest
        finally:
            reader.close()
        wal = pathlib.Path(str(path)+"-wal")
        wal_bytes = wal.stat().st_size if wal.exists() else 0
        assert wal_bytes > 32, (mode,wal_bytes)
    finally:
        if proc.is_alive(): proc.kill()
        proc.join(10)
        rx.close()
    assert proc.exitcode == -signal.SIGKILL, proc.exitcode
    return dict(mode=mode, wal_bytes=wal_bytes,exitcode=proc.exitcode)

def reject(db, packet, reason, truth, seq, markers):
    try:
        apply_page(db,packet)
    except Reject as exc:
        assert str(exc) == reason,(str(exc),reason)
    else:
        raise AssertionError("invalid packet accepted: "+reason)
    verify(db,truth,seq,markers)

def run(root,multiplier):
    truth = {f"{rep:02d}/{key}":body for rep in range(multiplier) for key,body in donor["fdocs"]}
    n = len(truth)
    path = root / f"incremental-{n}.sqlite"
    db = connect(path)
    create(db)
    db.executescript("CREATE TABLE checkpoint(singleton INTEGER PRIMARY KEY CHECK(singleton=1),seq INTEGER NOT NULL,digest TEXT NOT NULL); CREATE TABLE receipts(seq INTEGER PRIMARY KEY,packet TEXT NOT NULL);")
    with db:
        for key,body in truth.items(): put(db,key,body)
        db.execute("INSERT INTO checkpoint VALUES(1,0,?)",(corpus_digest(truth),))
    markers = ["incremental marker","Cafe\u0301","ภาษาไทย","著作権","公共领域","atomic crash marker"]
    verify(db,truth,0,markers)
    keys = sorted(truth)
    p1,next_truth = page_for(truth,1,[("delete",keys[0],None),("put",keys[1],"incremental marker Café"),("put","new-th","incremental marker ภาษาไทย")])
    start = time.perf_counter_ns()
    assert apply_page(db,p1) == "applied"
    apply_us = (time.perf_counter_ns()-start)//1000
    truth = next_truth
    verify(db,truth,1,markers)
    assert apply_page(db,p1) == "duplicate"
    verify(db,truth,1,markers)

    p2,t2 = page_for(truth,2,[("put","new-ja","incremental marker 著作権"),("put","new-zh","incremental marker 公共领域"),("delete","new-th",None)])
    bad = copy.deepcopy(p1); bad["target"] = "0"*64
    reject(db,bad,"conflicting_replay",truth,1,markers)
    bad = copy.deepcopy(p2); bad["seq"] = 3
    reject(db,bad,"gap_or_base_drift",truth,1,markers)
    bad = copy.deepcopy(p2); bad["base"] = "0"*64
    reject(db,bad,"gap_or_base_drift",truth,1,markers)
    bad = copy.deepcopy(p2); bad["target"] = "0"*64
    reject(db,bad,"target_drift",truth,1,markers)
    bad = copy.deepcopy(p2); bad["operations"].append(("put","new-ja","duplicate key"))
    reject(db,bad,"operation_identity",truth,1,markers)
    bad = copy.deepcopy(p2); bad["operations"].append(("delete","not-present",None))
    reject(db,bad,"invalid_operation",truth,1,markers)
    bad = copy.deepcopy(p2); bad["operations"] = [("put",f"overflow-{i}","test") for i in range(129)]
    reject(db,bad,"sequence_or_bound",truth,1,markers)
    assert apply_page(db,p2) == "applied"
    truth=t2
    verify(db,truth,2,markers)
    # Force dirty WAL pages beyond the small cache, then kill after cursor write,
    # before commit, and replay the identical page after recovery.
    p3,t3 = page_for(truth,3,[("put",f"crash-{i:03d}","atomic crash marker "+("fixture payload "*256)) for i in range(48)])
    db.close()
    before = kill_at(path,p3,"before",truth,2)
    db = connect(path)
    verify(db,truth,2,markers)
    assert find(db,"atomic crash marker")[0] == []
    assert apply_page(db,p3) == "applied"
    truth=t3
    verify(db,truth,3,markers)
    p4,t4=page_for(truth,4,[("delete","crash-000",None),("put","crash-001","committed replacement marker")])
    db.close()
    after=kill_at(path,p4,"after",truth,3)
    db=connect(path)
    truth=t4
    verify(db,truth,4,markers+["committed replacement marker"])
    assert apply_page(db,p4) == "duplicate"
    assert apply_page(db,p1) == "duplicate"
    verify(db,truth,4,markers+["committed replacement marker"])
    db.close()
    print(json.dumps(dict(documents_initial=n,documents_final=len(truth),sqlite=sqlite3.sqlite_version,
        first_page_apply_us=apply_us,accepted_pages=4,duplicate_replays=3,rejected_packets=7,
        crash_witnesses=[before,after],cursor_index_atomicity="PASS",exact_source_index_oracle="PASS",
        scope="generated pages; digest integrity only; process crash, not power-loss"),ensure_ascii=False),flush=True)

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        for multiplier in (1,10):
            run(pathlib.Path(tmp),multiplier)
    print("WAVE_J_INCREMENTAL_ATOMIC_PASS=1",flush=True)
