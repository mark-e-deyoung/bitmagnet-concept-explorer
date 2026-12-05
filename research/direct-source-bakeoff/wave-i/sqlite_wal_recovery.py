"""Synthetic public R&D: reuse Wave H exact NFC/FTS5 primitives.
WAL snapshot isolation, competing writer, process SIGKILL and backup at two scales.
Not power-loss, semantic relevance, service deployment or real corpus qualification.
"""
import json
import multiprocessing as mp
import pathlib
import runpy
import signal
import sqlite3
import statistics
import sys
import tempfile
import time
import unicodedata

# Wave H is an executable script, not a library. Run its unchanged prior gate,
# then reuse the exact function objects; do not copy/fork its implementation.
wave_h = pathlib.Path(__file__).resolve().parents[1] / "wave-h"
sys.path.insert(0, str(wave_h))
donor = runpy.run_path(str(wave_h / "sqlite_lifecycle.py"))
create, put, drop, audit, find = (donor[name] for name in ("create", "put", "drop", "audit", "find"))
oracle = donor["oracle"]
fdocs, fqueries = donor["fdocs"], donor["fqueries"]
assert len(fdocs) == 1000
assert len({i for i, _ in fdocs}) == 1000
assert len(fqueries) == 6

def connect(path, timeout=2.0):
    db = sqlite3.connect(path, timeout=timeout)
    assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA wal_autocheckpoint=0")
    return db

def hits(db, term):
    return find(db, term)[0]

def measure(db, docs, queries):
    receipts = []
    for _, term, want in queries:
        assert sorted(want) == oracle(docs, term)
        times = []
        for _ in range(5):
            start = time.perf_counter_ns()
            actual, mode, candidates = find(db, term)
            times.append((time.perf_counter_ns() - start) // 1000)
            assert actual == sorted(want), (term, len(actual), len(want))
        receipts.append(dict(term=term, mode=mode, expected=len(want), candidates=candidates,
                             repeats=len(times), median_us=statistics.median(times), max_us=max(times)))
    return receipts

def crash_worker(path, mode, tx):
    """No clean close: the parent kills this real process after the write witness."""
    db = connect(path)
    db.execute("PRAGMA cache_size=10")
    db.execute("BEGIN IMMEDIATE")
    if mode == "uncommitted":
        # Force dirty pages beyond the tiny page cache, including FTS pages.
        for i in range(96):
            put(db, f"crash-{i:03d}", f"uncommitted crash marker {i:03d} " + ("fixture payload " * 256))
    else:
        put(db, "crash-committed", "committed crash marker")
        db.commit()
    tx.send({"mode": mode, "pid": __import__("os").getpid(), "in_transaction": db.in_transaction})
    # No normal cleanup; bounded by parent poll/join and outer runner timeout.
    while True:
        time.sleep(1)

def kill_after_write(path, mode):
    ctx = mp.get_context("fork")
    rx, tx = ctx.Pipe(duplex=False)
    process = ctx.Process(target=crash_worker, args=(path, mode, tx))
    process.start()
    tx.close()
    try:
        assert rx.poll(15), (mode, "writer witness timeout")
        msg = rx.recv()
        assert process.is_alive() and msg["mode"] == mode
        assert msg["in_transaction"] is (mode == "uncommitted"), msg
        wal = pathlib.Path(str(path) + "-wal")
        bytes_before_kill = wal.stat().st_size if wal.exists() else 0
        # A nonempty WAL is required, not just an in-memory uncommitted write.
        assert bytes_before_kill > 32, (mode, bytes_before_kill)
    finally:
        if process.is_alive():
            process.kill()
        process.join(10)
        rx.close()
    assert process.exitcode == -signal.SIGKILL, process.exitcode
    return dict(mode=mode, witness=msg, wal_bytes_before_kill=bytes_before_kill, exitcode=process.exitcode)

def run_scale(root, multiplier):
    # Fixed identities from the existing frozen donor, replicated with known ID prefixes.
    docs = [(f"{rep:02d}/{i}", body) for rep in range(multiplier) for i, body in fdocs]
    queries = [(locale, term, [f"{rep:02d}/{i}" for rep in range(multiplier) for i in ids])
               for locale, term, ids in fqueries]
    path = root / f"scale-{len(docs)}.sqlite"
    db = connect(path)
    create(db)
    start = time.perf_counter_ns()
    with db:
        for i, body in docs:
            put(db, i, body)
    build_us = (time.perf_counter_ns() - start) // 1000
    audit(db, docs)
    db.commit()
    metrics = measure(db, docs, queries)
    page_size = db.execute("PRAGMA page_size").fetchone()[0]
    db.close()

    # Real independent connections, reader snapshot while writer commits.
    reader, writer, contender = connect(path), connect(path), connect(path, timeout=0.1)
    reader.execute("BEGIN")
    old_term = queries[0][1]
    prior = sorted(queries[0][2])
    assert prior and hits(reader, old_term) == prior
    old_id = prior[0]
    writer.execute("BEGIN IMMEDIATE")
    drop(writer, old_id)
    put(writer, old_id, "wal replacement marker")
    put(writer, "wal-added", "wal added marker")
    assert hits(reader, old_term) == prior
    assert hits(reader, "wal added marker") == []
    busy = False
    try:
        contender.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        busy = exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
    else:
        contender.rollback()
    assert busy, "competing writer was not refused with SQLITE_BUSY"
    writer.commit()
    assert hits(reader, old_term) == prior, "reader lost its original snapshot"
    assert hits(reader, "wal added marker") == []
    assert hits(contender, old_term) == [i for i in prior if i != old_id]
    assert hits(contender, "wal added marker") == ["wal-added"]
    reader.rollback()
    assert hits(reader, "wal replacement marker") == [old_id]
    assert hits(reader, "wal added marker") == ["wal-added"]
    for connection in (reader, writer, contender):
        connection.close()
    expected = [(i, body) for i, body in docs if i != old_id]
    expected.extend([(old_id, "wal replacement marker"), ("wal-added", "wal added marker")])

    uncommitted = kill_after_write(path, "uncommitted")
    db = connect(path)
    audit(db, expected)
    db.commit()
    assert hits(db, "uncommitted crash marker") == []
    db.close()

    committed = kill_after_write(path, "committed")
    expected.append(("crash-committed", "committed crash marker"))
    db = connect(path)
    audit(db, expected)
    db.commit()
    assert hits(db, "committed crash marker") == ["crash-committed"]
    assert hits(db, "uncommitted crash marker") == []
    for _, term, _ in queries:
        assert hits(db, term) == oracle(expected, term)
    assert db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    backup_path = root / f"scale-{len(docs)}.backup.sqlite"
    dest = sqlite3.connect(backup_path)
    db.backup(dest)
    db.close()
    audit(dest, expected)
    dest.commit()
    assert hits(dest, "committed crash marker") == ["crash-committed"]
    assert hits(dest, "uncommitted crash marker") == []
    for _, term, _ in queries:
        assert hits(dest, term) == oracle(expected, term)
    dest.close()
    print(json.dumps(dict(cohort="wave-i", documents=len(docs), build_us=build_us,
        sqlite=sqlite3.sqlite_version, unicode=unicodedata.unidata_version, page_size=page_size,
        db_bytes=path.stat().st_size, backup_bytes=backup_path.stat().st_size,
        query_metrics=metrics, reader_snapshot="PASS", competing_writer_busy="PASS",
        crash_witnesses=[uncommitted, committed], backup_restore="PASS",
        qualification="process-crash only; no power-loss claim"), ensure_ascii=False), flush=True)

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        for multiplier in (1, 10):
            run_scale(pathlib.Path(tmp), multiplier)
    print("WAVE_I_SQLITE_WAL_PASS=1", flush=True)
