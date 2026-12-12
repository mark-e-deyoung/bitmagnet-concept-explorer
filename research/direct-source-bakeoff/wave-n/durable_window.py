"""Synthetic-only durable OAI window experiment, using existing Wave K index.

The fixed owned fixture establishes a known origin day, not the genesis of
any external repository. Completed captures come from the existing loopback
donor. This is not a production client, provider admission or source authority.
"""
import datetime as dt
import hashlib
import json
import multiprocessing as mp
import pathlib
import re
import runpy
import sqlite3
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

K = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] / "wave-k" / "oai_pmh.py"))
S = K["S"]
connect, init, stage, apply_staged, snapshot, check, identify, Rejected = (
    K[n] for n in ("connect", "init", "stage", "apply_staged", "snapshot", "check", "identify", "Rejected")
)
day, must = K["date"], K["must"]
D1, D2, D3, D4, D5 = (K[n] for n in ("D1", "D2", "D3", "D4", "D5"))
D0 = (day(D1) - dt.timedelta(days=1)).isoformat()
A, B, C, D, E = (K[n] for n in "ABCDE")
INITIAL = {key: title for key, _, title in K["INITIAL"]}
DELTA = {A: "new Café", C: "new 著作権", E: "unchanged sentinel"}


def emit(case, **details):
    print(json.dumps({"case": case, **details}, ensure_ascii=False), flush=True)


def setup(db, witness=None):
    """Initialize the owned fixture schema atomically; refuse legacy partial state."""
    db.execute("BEGIN IMMEDIATE")
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        expected = {"docs", "lex", "versions", "watermark", "captured_window"}
        if version == 1:
            must(expected <= tables, "incomplete_initialization")
            verify_projection(db)
            db.commit()
            return "existing"
        must(version == 0 and not tables, "incomplete_initialization")
        # No completed fixture day yet. All DDL and marker share one transaction.
        K["init_in_transaction"](db, D0)
        db.execute("""CREATE TABLE captured_window(
            ref TEXT PRIMARY KEY, digest TEXT NOT NULL, payload TEXT NOT NULL,
            applied INTEGER NOT NULL CHECK(applied IN (0,1)))""")
        db.execute("PRAGMA user_version=1")
        if witness:
            witness("before")
        db.commit()
        if witness:
            witness("after")
        return "initialized"
    except BaseException:
        db.rollback()
        raise


def capture_document(ref, start, end, rows):
    must(type(ref) is str and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", ref), "capture_ref")
    must(day(D1) <= day(start) <= day(end), "window_order")
    must(type(rows) is dict and len(rows) <= 64, "row_bound")
    output = []
    for key, pair in rows.items():
        must(type(key) is str and key.startswith("oai:fixture:") and len(key) <= 128, "row_identity")
        must(type(pair) in (tuple, list) and len(pair) == 2, "row_shape")
        stamp, value = pair
        must(day(start) <= day(stamp) <= day(end), "out_of_window")
        must(value is None or (type(value) is str and 0 < len(value) <= 8192), "row_value")
        output.append([key, stamp, value])
    return {"profile": "generated-oai-day-v1", "ref": ref, "start": start, "end": end,
            "rows": sorted(output, key=lambda row: row[0])}


def encoded(doc):
    payload = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    raw = payload.encode("utf-8")
    must(len(raw) <= 2 * 1024 * 1024, "capture_bound")
    return payload, hashlib.sha256(raw).hexdigest()


def remember(db, doc):
    # Caller supplies a *completed* owned stage, not a failed/empty substitute.
    must(type(doc) is dict, "capture_shape")
    try:
        payload, digest = encoded(doc)
        read_capture(doc.get("ref"), digest, payload)
    except Rejected:
        raise
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError) as exc:
        raise Rejected("capture_shape") from exc
    db.execute("BEGIN IMMEDIATE")
    try:
        verify_projection(db)
        row = db.execute("SELECT digest,payload,applied FROM captured_window WHERE ref=?", (doc["ref"],)).fetchone()
        if row:
            must(row[:2] == (digest, payload), "capture_conflict")
        else:
            must(db.execute("SELECT count(*) FROM captured_window").fetchone()[0] < 16, "capture_count_bound")
            db.execute("INSERT INTO captured_window VALUES(?,?,?,0)", (doc["ref"], digest, payload))
        db.commit()
        return digest
    except BaseException:
        db.rollback()
        raise


def read_capture(ref, digest, payload):
    """Refuse malformed retained bytes with controlled diagnostics."""
    must(type(payload) is str and type(digest) is str, "capture_shape")
    try:
        raw = payload.encode("utf-8")
        must(len(raw) <= 2 * 1024 * 1024, "capture_bound")
        must(digest == hashlib.sha256(raw).hexdigest(), "capture_integrity")
        doc = json.loads(payload)
        must(type(doc) is dict and set(doc) == {"profile", "ref", "start", "end", "rows"},
             "capture_shape")
        values = doc["rows"]
        must(type(values) is list and len(values) <= 64, "capture_shape")
        rows = {}
        for row in values:
            must(type(row) is list and len(row) == 3 and type(row[0]) is str
                 and row[0] not in rows, "capture_shape")
            rows[row[0]] = (row[1], row[2])
        must(encoded(capture_document(ref, doc["start"], doc["end"], rows)) == (payload, digest),
             "capture_shape")
        return doc, rows
    except Rejected:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError, RecursionError) as exc:
        raise Rejected("capture_shape") from exc


def verify_projection(db):
    """Check bounded retained receipts against actual fixture state, without repair.

    Consistency is not issuer authentication. Reconstruct only a temporary
    expectation from the existing receipt table; do not create another ledger.
    """
    must(db.in_transaction, "publication_transaction_required")
    try:
        must(db.execute("PRAGMA user_version").fetchone() == (1,), "state_integrity")
        receipts = db.execute(
            "SELECT ref,digest,payload,applied FROM captured_window ORDER BY ref LIMIT 17"
        ).fetchall()
        must(len(receipts) <= 16, "capture_count_bound")
        history, latest, intervals = {}, {}, []
        for ref, digest, payload, applied in receipts:
            must(type(applied) is int and applied in (0, 1), "state_integrity")
            doc, rows = read_capture(ref, digest, payload)
            if not applied:
                continue
            intervals.append((day(doc["start"]), day(doc["end"])))
            for key, (stamp, value) in rows.items():
                identity = key, stamp
                must(identity not in history or history[identity] == value, "same_day_history_conflict")
                history[identity] = value
                if key not in latest or stamp > latest[key][0]:
                    latest[key] = (stamp, value)
        watermark = day(D0)
        for start, end in sorted(intervals):
            must(start <= watermark + dt.timedelta(days=1), "state_integrity")
            watermark = max(watermark, end)
        must(db.execute("SELECT singleton,until_day FROM watermark LIMIT 2").fetchall()
             == [(1, watermark.isoformat())], "state_integrity")
        want_versions = sorted((key, stamp, int(value is None), value)
                               for key, (stamp, value) in latest.items())
        must(db.execute("SELECT id,stamp,deleted,value FROM versions ORDER BY id LIMIT 1025").fetchall()
             == want_versions, "state_integrity")
        want_docs = {key: value for key, (_, value) in latest.items() if value is not None}
        docs = db.execute("SELECT rowid,id,raw,normalized FROM docs ORDER BY rowid LIMIT 1025").fetchall()
        normalize = K["J"]["donor"]["nfc"]
        must(len(docs) == len(want_docs) and {key: raw for _, key, raw, _ in docs} == want_docs,
             "state_integrity")
        must(all(normalize(raw) == norm for _, _, raw, norm in docs), "state_integrity")
        must(db.execute("SELECT rowid,body FROM lex ORDER BY rowid LIMIT 1025").fetchall()
             == [(rowid, norm) for rowid, _, _, norm in docs], "state_integrity")
    except Rejected:
        raise
    except (sqlite3.DatabaseError, ValueError, TypeError, OverflowError) as exc:
        raise Rejected("state_integrity") from exc


def check_applied_history(db, rows):
    # Bounded by the existing capture receipt table; no second version ledger.
    # Same-day contradictions are held, even when the version table has advanced.
    for ref, digest, payload in db.execute(
        "SELECT ref,digest,payload FROM captured_window WHERE applied=1"
    ):
        _, old_rows = read_capture(ref, digest, payload)
        for key in rows.keys() & old_rows.keys():
            if rows[key][0] == old_rows[key][0]:
                must(rows[key] == old_rows[key], "same_day_history_conflict")


def apply_window(db, ref, expected, witness=None):
    """Publish stage, existing index/version state and receipt atomically."""
    db.execute("BEGIN IMMEDIATE")
    try:
        verify_projection(db)
        entry = db.execute("SELECT digest,payload,applied FROM captured_window WHERE ref=?", (ref,)).fetchone()
        must(entry is not None, "unknown_capture")
        digest, payload, applied = entry
        must(digest == expected, "capture_integrity")
        doc, rows = read_capture(ref, digest, payload)
        if applied:
            db.commit()
            return "duplicate"
        old = day(snapshot(db)[2])
        must(day(doc["start"]) <= old + dt.timedelta(days=1), "uncovered_window_gap")
        check_applied_history(db, rows)
        # No second reconciliation engine: use the existing Wave K mutation.
        apply_staged(db, rows, doc["end"])
        db.execute("UPDATE captured_window SET applied=1 WHERE ref=?", (ref,))
        verify_projection(db)
        if witness:
            witness("before")
        db.commit()
        if witness:
            witness("after")
        return "applied"
    except BaseException:
        db.rollback()
        raise


def state(db):
    return snapshot(db), db.execute("SELECT ref,digest,payload,applied FROM captured_window ORDER BY ref").fetchall()


def refuses(db, fn, reason):
    before = state(db)
    try:
        fn()
    except Rejected as exc:
        assert str(exc) == reason, (str(exc), reason)
    else:
        raise AssertionError("unexpected acceptance: " + reason)
    assert state(db) == before


def fetch(mode, start, end, ref):
    S.mode = mode
    S.calls = []
    if mode == "delta":
        S.expired_once = False
    rows, pages, restarts = stage(S.base, start, end)
    if mode == "delta":
        assert (pages, restarts, len(S.calls)) == (2, 1, 4)
    return capture_document(ref, start, end, rows)


def genesis(root):
    # Reproduce the legacy origin defect with the actual prior guard.
    L = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] / "wave-l" / "window_guard.py"))
    delta = fetch("delta", D2, D3, "delta")
    with connect(root / "legacy.sqlite") as db:
        init(db)
        assert snapshot(db)[0] == {} and snapshot(db)[2] == D1
        L["guarded"](db, {k: (s, v) for k, s, v in delta["rows"]}, D2, D3)
        assert E not in snapshot(db)[0] and snapshot(db)[2] == D3
        emit("legacy_genesis_skip", verdict="REPRODUCED", missed_initial_record=True)
    db.close()
    with connect(root / "corrected.sqlite") as db:
        setup(db)
        assert snapshot(db)[0] == {} and snapshot(db)[2] == D0
        pin = remember(db, delta)
        refuses(db, lambda: apply_window(db, "delta", pin), "uncovered_window_gap")
        emit("genesis_gap", verdict="EXPECTED_REFUSAL", watermark=D0)
        first = fetch("initial", D1, D1, "initial")
        assert apply_window(db, "initial", remember(db, first)) == "applied"
        check(db, INITIAL, D1)
        assert remember(db, delta) == pin
        assert apply_window(db, "delta", pin) == "applied"
        check(db, DELTA, D3)
        assert db.execute("SELECT id FROM versions WHERE deleted=1 ORDER BY id").fetchall() == [(B,), (D,)]
        assert apply_window(db, "delta", pin) == "duplicate"
        emit("contiguous_recovery", verdict="PASS", watermark=D3, tombstones=2)
        changed = capture_document("delta", D2, D3, {A: (D2, "different")})
        refuses(db, lambda: remember(db, changed), "capture_conflict")
        refuses(db, lambda: apply_window(db, "delta", "0" * 64), "capture_integrity")
        emit("identity_and_pin", verdict="EXPECTED_REFUSAL", cases=2)
        empty = fetch("empty", D5, D5, "empty")
        empty_pin = remember(db, empty)
        refuses(db, lambda: apply_window(db, "empty", empty_pin), "uncovered_window_gap")
        later = fetch("later", D4, D4, "later")
        assert apply_window(db, "later", remember(db, later)) == "applied"
        assert apply_window(db, "empty", empty_pin) == "applied"
        check(db, dict(DELTA, **{D: "later resurrect 公共领域"}), D5)
        emit("empty_requires_contiguity", verdict="PASS", watermark=D5)
        # A failed continuation never enters the staging table.
        before = state(db)
        try:
            remember(db, fetch("mid_empty", D2, D3, "failed"))
        except Rejected as exc:
            assert str(exc) == "noRecordsMatch"
        else:
            raise AssertionError("failed stage persisted")
        assert state(db) == before
        emit("failed_continuation", verdict="EXPECTED_REFUSAL")
    db.close()


def crash_worker(path, ref, pin, boundary, pipe):
    db = connect(path)
    try:
        def witness(phase):
            if phase == boundary:
                pipe.send(phase)
                time.sleep(30)
        apply_window(db, ref, pin, witness)
    finally:
        db.close()
        pipe.close()


def stop_at(ctx, path, pin, boundary, expected_state):
    reader, writer = ctx.Pipe(duplex=False)
    child = ctx.Process(target=crash_worker, args=(path, "delta", pin, boundary, writer))
    child.start()
    writer.close()
    try:
        assert reader.poll(10), "no child transaction witness"
        assert reader.recv() == boundary
        # Independently observe committed state while the child is stopped.
        with sqlite3.connect(path, timeout=2) as db:
            actual = state(db)
            assert actual == expected_state
        db.close()
    finally:
        if child.is_alive():
            child.kill()
        child.join(5)
        reader.close()
    assert not child.is_alive() and child.exitcode != 0
    with connect(path) as db:
        assert state(db) == expected_state
    db.close()
    emit("crash_" + boundary, verdict="PASS")


def writer_worker(path, ref, pin, ready, output):
    db = connect(path)
    try:
        assert ready.wait(8)
        output.put(apply_window(db, ref, pin))
    finally:
        db.close()


def recovery(root):
    path = root / "recovery.sqlite"
    with connect(path) as db:
        setup(db)
        first = fetch("initial", D1, D1, "initial")
        assert apply_window(db, "initial", remember(db, first)) == "applied"
        delta = fetch("delta", D2, D3, "delta")
        pin = remember(db, delta)
        before = state(db)
    db.close()
    # Expected committed state derived using a separate owned control database.
    control = root / "control.sqlite"
    with connect(control) as db:
        setup(db)
        apply_window(db, "initial", remember(db, first))
        assert remember(db, delta) == pin
        apply_window(db, "delta", pin)
        check(db, DELTA, D3)
        after = state(db)
    db.close()
    ctx = mp.get_context("fork")
    stop_at(ctx, path, pin, "before", before)
    stop_at(ctx, path, pin, "after", after)
    with connect(path) as db:
        assert apply_window(db, "delta", pin) == "duplicate"
        check(db, DELTA, D3)
        later = fetch("later", D4, D4, "later")
        later_pin = remember(db, later)
    db.close()
    ready = ctx.Event()
    output = ctx.Queue()
    children = [ctx.Process(target=writer_worker, args=(path, "later", later_pin, ready, output)) for _ in range(2)]
    try:
        for child in children:
            child.start()
        ready.set()
        outcomes = sorted(output.get(timeout=12) for _ in children)
        assert outcomes == ["applied", "duplicate"], outcomes
        for child in children:
            child.join(5)
            assert child.exitcode == 0
    finally:
        for child in children:
            if child.is_alive():
                child.kill()
                child.join(5)
        output.close()
        output.join_thread()
    with connect(path) as db:
        check(db, dict(DELTA, **{D: "later resurrect 公共领域"}), D4)
        assert db.execute("SELECT count(*) FROM captured_window WHERE applied=1").fetchone() == (3,)
    db.close()
    emit("concurrent_duplicate", verdict="PASS", outcomes=outcomes)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        server = ThreadingHTTPServer(("127.0.0.1", 0), K["Server"])
        S.base = "http://127.0.0.1:" + str(server.server_port) + "/oai"
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            identify(S.base)
            {"genesis": genesis, "recovery": recovery}[sys.argv[2]](pathlib.Path(tmp))
            emit("wave_n", verdict="PASS", lane=sys.argv[2], external_provider=False)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(5)
