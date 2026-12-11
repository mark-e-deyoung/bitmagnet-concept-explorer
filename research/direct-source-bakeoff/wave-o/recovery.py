"""Wave O: bounded generated fixture bootstrap, overlap and acquisition recovery.

No external repository, provider admission, production data or source truth.
Use the exact predecessor and existing H/K/N schemas and mutation machinery.
"""
import json
import multiprocessing as mp
import pathlib
import runpy
import sqlite3
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

N = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] / "wave-n" / "durable_window.py"))
K, S = N["K"], N["S"]
connect, setup, capture, remember, apply, state, check, fetch, Rejected = (
    N[key] for key in ("connect", "setup", "capture_document", "remember",
                      "apply_window", "state", "check", "fetch", "Rejected")
)
D0, D1, D2, D3, D4, D5 = (N[key] for key in ("D0", "D1", "D2", "D3", "D4", "D5"))
A, B, C, D, E = (N[key] for key in "ABCDE")
INITIAL, DELTA = N["INITIAL"], N["DELTA"]
CTX = mp.get_context("fork")


def emit(case, **details):
    print(json.dumps({"case": case, **details}, ensure_ascii=False), flush=True)


def observe_schema(path):
    db = sqlite3.connect(path, timeout=2)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        watermark = db.execute("SELECT until_day FROM watermark").fetchall() if "watermark" in tables else []
        return version, tables, watermark
    finally:
        db.close()


def pause(pipe, phase):
    pipe.send(phase)
    time.sleep(30)


def owned_stop(target, args, expected_phase, observe):
    reader, writer = CTX.Pipe(duplex=False)
    child = CTX.Process(target=target, args=(*args, writer))
    child.start()
    writer.close()
    try:
        assert reader.poll(12), "missing interruption witness"
        assert reader.recv() == expected_phase
        observe()
    finally:
        if child.is_alive():
            child.kill()
        child.join(5)
        reader.close()
    assert not child.is_alive() and child.exitcode != 0


def legacy_setup_worker(path, predecessor, pipe):
    old = runpy.run_path(str(predecessor))
    fn = old["setup"]
    env = fn.__globals__
    original = env["init"]
    def interrupted(db):
        original(db)
        pause(pipe, "legacy_origin_committed")
    env["init"] = interrupted
    db = old["connect"](path)
    try:
        fn(db)
    finally:
        db.close()


def setup_worker(path, boundary, pipe):
    db = connect(path)
    try:
        setup(db, lambda phase: pause(pipe, phase) if phase == boundary else None)
    finally:
        db.close()


def bootstrap(root, predecessor):
    old = root / "legacy.sqlite"
    def partial():
        version, tables, watermark = observe_schema(old)
        assert version == 0 and "captured_window" not in tables
        assert watermark == [(D1,)]
    owned_stop(legacy_setup_worker, (old, predecessor), "legacy_origin_committed", partial)
    partial()
    emit("legacy_initialization_interruption", verdict="REPRODUCED")
    db = connect(old)
    try:
        before = observe_schema(old)
        try:
            setup(db)
        except Rejected as exc:
            assert str(exc) == "incomplete_initialization"
        else:
            raise AssertionError("partial legacy schema accepted")
        assert observe_schema(old) == before
    finally:
        db.close()
    emit("partial_legacy_refusal", verdict="PASS")

    path = root / "atomic.sqlite"
    def blank():
        assert observe_schema(path) == (0, set(), [])
    def initialized():
        version, tables, watermark = observe_schema(path)
        assert version == 1 and {"docs", "lex", "versions", "watermark", "captured_window"} <= tables
        assert watermark == [(D0,)]
    owned_stop(setup_worker, (path, "before"), "before", blank)
    blank()
    emit("bootstrap_crash_before_commit", verdict="PASS")
    owned_stop(setup_worker, (path, "after"), "after", initialized)
    initialized()
    emit("bootstrap_crash_after_commit", verdict="PASS")
    db = connect(path)
    try:
        assert setup(db) == "existing"
        doc = capture("initial", D1, D1, {k: (D1, v) for k, v in INITIAL.items()})
        assert apply(db, "initial", remember(db, doc)) == "applied"
        before = state(db)
        assert setup(db) == "existing" and state(db) == before
        check(db, INITIAL, D1)
    finally:
        db.close()
    emit("bootstrap_retry_preserves_data", verdict="PASS")


def seed(db, module=N):
    module["setup"](db)
    doc = module["capture_document"]("initial", D1, D1, {k: (D1, v) for k, v in INITIAL.items()})
    assert module["apply_window"](db, "initial", module["remember"](db, doc)) == "applied"


def stage_documents(db):
    delta = capture("delta", D2, D3, {A: (D2, "new Café"), B: (D2, None),
                                    C: (D3, "new 著作権"), D: (D3, None)})
    later = capture("later", D4, D4, {D: (D4, "later resurrect 公共领域")})
    return [(doc["ref"], remember(db, doc)) for doc in (delta, later)]


def competing_worker(path, ref, pin, start, output):
    db = connect(path)
    try:
        assert start.wait(8)
        try:
            result = apply(db, ref, pin)
        except Rejected as exc:
            result = str(exc)
        output.put((ref, result))
    finally:
        db.close()


def compete(path, requests):
    start, output = CTX.Event(), CTX.Queue()
    children = [CTX.Process(target=competing_worker, args=(path, ref, pin, start, output))
                for ref, pin in requests]
    try:
        for child in children:
            child.start()
        start.set()
        results = dict(output.get(timeout=12) for _ in children)
        for child in children:
            child.join(5)
            assert child.exitcode == 0
        return results
    finally:
        for child in children:
            if child.is_alive():
                child.kill()
                child.join(5)
        output.close()
        output.join_thread()


def overlap(root, predecessor):
    # Reproduce stale contradiction being hidden by latest-only version state.
    old = runpy.run_path(str(predecessor))
    db = old["connect"](root / "legacy-history.sqlite")
    try:
        seed(db, old)
        for ref, start, end, rows in [
            ("delta", D2, D3, {D: (D3, None)}),
            ("later", D4, D4, {D: (D4, "newer")}),
            ("contradiction", D3, D3, {D: (D3, "contradiction")}),
        ]:
            doc = old["capture_document"](ref, start, end, rows)
            assert old["apply_window"](db, ref, old["remember"](db, doc)) == "applied"
        assert old["snapshot"](db)[0][D] == "newer"
        assert db.execute("SELECT applied FROM captured_window WHERE ref='contradiction'").fetchone() == (1,)
    finally:
        db.close()
    emit("legacy_hidden_same_day_conflict", verdict="REPRODUCED")

    path = root / "overlap.sqlite"
    db = connect(path)
    try:
        seed(db)
        requests = stage_documents(db)
    finally:
        db.close()
    outcomes = compete(path, requests)
    assert outcomes["delta"] == "applied"
    assert outcomes["later"] in ("applied", "uncovered_window_gap")
    db = connect(path)
    try:
        if outcomes["later"] == "uncovered_window_gap":
            assert apply(db, *requests[1]) == "applied"
        truth = dict(DELTA, **{D: "later resurrect 公共领域"})
        check(db, truth, D4)
        emit("distinct_contiguous_windows", verdict="PASS", outcomes=outcomes)
        changed = capture("stale-conflict", D3, D3, {D: (D3, "contradiction")})
        pin = remember(db, changed)
        N["refuses"](db, lambda: apply(db, "stale-conflict", pin), "same_day_history_conflict")
        # Identical older observation is admissible and cannot resurrect the deletion.
        repeat = capture("old-identical", D3, D3, {D: (D3, None)})
        assert apply(db, "old-identical", remember(db, repeat)) == "applied"
        check(db, truth, D4)
        emit("historical_conflict_and_identical_overlap", verdict="PASS")
        # Distinct captures, same day, contradictory values and disjoint extra rows.
        left_key, right_key = "oai:fixture:left", "oai:fixture:right"
        documents = [
            capture("left", D5, D5, {A: (D5, "left"), left_key: (D5, "left only")}),
            capture("right", D5, D5, {A: (D5, "right"), right_key: (D5, "right only")}),
        ]
        pins = [(doc["ref"], remember(db, doc)) for doc in documents]
    finally:
        db.close()
    outcomes = compete(path, pins)
    assert sorted(outcomes.values()) == ["applied", "same_day_history_conflict"]
    winner = next(ref for ref in outcomes if outcomes[ref] == "applied")
    db = connect(path)
    try:
        truth[A] = winner
        truth["oai:fixture:" + winner] = winner + " only"
        check(db, truth, D5)
        assert db.execute("SELECT ref FROM captured_window WHERE ref IN ('left','right') AND applied=1").fetchall() == [(winner,)]
    finally:
        db.close()
    emit("competing_same_day_conflict", verdict="PASS", outcomes=outcomes)


def acquisition_worker(path, pipe):
    # Interrupt the existing staged acquisition at the boundary before page 2.
    # No partial continuation is persisted; restart the complete fixture window.
    env = N["stage"].__globals__
    request = env["request"]
    calls = 0
    def observed(base, params):
        nonlocal calls
        calls += 1
        if calls == 2:
            assert set(params) == {"verb", "resumptionToken"}
            pause(pipe, "before_continuation")
        return request(base, params)
    env["request"] = observed
    doc = fetch("overlap", D2, D3, "delta")
    db = connect(path)
    try:
        remember(db, doc)
    finally:
        db.close()


def acquisition(root):
    path = root / "acquisition.sqlite"
    db = connect(path)
    try:
        seed(db)
        before = state(db)
    finally:
        db.close()
    S.mode, S.calls = "overlap", []
    def unchanged():
        db = connect(path)
        try:
            assert state(db) == before
        finally:
            db.close()
        assert S.calls == [{"verb": "ListRecords", "metadataPrefix": "oai_dc", "from": D2, "until": D3}]
    owned_stop(acquisition_worker, (path,), "before_continuation", unchanged)
    unchanged()
    emit("interrupted_partial_acquisition", verdict="PASS", requests_before_stop=1)
    doc = fetch("overlap", D2, D3, "delta")
    assert len(S.calls) == 2 and "from" in S.calls[0] and "resumptionToken" in S.calls[1]
    db = connect(path)
    try:
        assert apply(db, "delta", remember(db, doc)) == "applied"
        check(db, DELTA, D3)
        assert db.execute("SELECT count(*) FROM captured_window WHERE applied=1").fetchone() == (2,)
    finally:
        db.close()
    emit("complete_window_restart", verdict="PASS", requests=2)


if __name__ == "__main__":
    lane = sys.argv[2]
    predecessor = pathlib.Path(sys.argv[3])
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        if lane == "bootstrap":
            bootstrap(root, predecessor)
        elif lane == "overlap":
            overlap(root, predecessor)
        elif lane == "acquisition":
            server = ThreadingHTTPServer(("127.0.0.1", 0), K["Server"])
            S.base = "http://127.0.0.1:" + str(server.server_port) + "/oai"
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                N["identify"](S.base)
                acquisition(root)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(5)
        else:
            raise ValueError("unsupported lane")
        emit("wave_o", verdict="PASS", lane=lane, external_provider=False)
