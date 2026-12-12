"""Owned fixture differential: malformed capture and realized-state consistency."""
import hashlib
import json
import pathlib
import runpy
import sys
import tempfile

N = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] / "wave-n" / "durable_window.py"))
OLD = runpy.run_path(sys.argv[2])
D0, D1, D2, D3 = (N[k] for k in ("D0", "D1", "D2", "D3"))
A, B = (N[k] for k in ("A", "B"))
INITIAL = N["INITIAL"]


def emit(case, **kw):
    print(json.dumps({"case": case, **kw}, ensure_ascii=False), flush=True)


def seed(db, module=N):
    module["setup"](db)
    doc = module["capture_document"]("initial", D1, D1, {k: (D1, v) for k, v in INITIAL.items()})
    assert module["apply_window"](db, "initial", module["remember"](db, doc)) == "applied"


def stage(db, module=N):
    doc = module["capture_document"]("delta", D2, D3, {A: (D2, "replacement"), B: (D3, None)})
    return doc, module["remember"](db, doc)


def reject(db, fn, reason=None):
    before = N["state"](db)
    changes = db.total_changes
    try:
        fn()
    except N["Rejected"] as exc:
        if reason is not None:
            assert str(exc) == reason, (str(exc), reason)
    else:
        raise AssertionError("unexpected acceptance")
    assert not db.in_transaction and db.total_changes == changes
    assert N["state"](db) == before


def run(root):
    db = OLD["connect"](root / "old.sqlite")
    try:
        seed(db, OLD)
        bad = OLD["capture_document"]("bad", D2, D2, {A: (D2, "x")})
        bad["extra"] = True
        OLD["remember"](db, bad)
        assert db.execute("SELECT applied FROM captured_window WHERE ref='bad'").fetchone() == (0,)
        emit("legacy_malformed_stage", verdict="REPRODUCED")
        _, pin = stage(db, OLD)
        with db:
            db.execute("UPDATE captured_window SET applied=1 WHERE ref='delta'")
        assert OLD["apply_window"](db, "delta", pin) == "duplicate"
        assert OLD["snapshot"](db)[0] == INITIAL
        emit("legacy_false_duplicate", verdict="REPRODUCED")
    finally:
        db.close()

    db = N["connect"](root / "malformed.sqlite")
    try:
        seed(db)
        doc = N["capture_document"]("bad", D2, D2, {A: (D2, "x")})
        bad_docs = [
            None, [], {}, doc | {"extra": True}, doc | {"profile": "other"},
            doc | {"rows": [doc["rows"][0], doc["rows"][0]]},
            doc | {"rows": [[A, D2]]}, doc | {"rows": "not rows"},
            doc | {"rows": [[A, D2, False]]}, doc | {"rows": [[A, D3, "outside"]]},
            doc | {"rows": [[[], D2, "wrong identity"]]}, doc | {"ref": None},
        ]
        for malformed in bad_docs:
            reject(db, lambda: N["remember"](db, malformed))
        emit("malformed_stage_refusal", verdict="PASS", controls=len(bad_docs))
        raw = '{"rows": []}'
        try:
            N["read_capture"]("bad", hashlib.sha256(raw.encode()).hexdigest(), raw)
        except N["Rejected"] as exc:
            assert str(exc) == "capture_shape"
        else:
            raise AssertionError("invalid retained capture accepted")
        emit("malformed_retained_shape", verdict="PASS")
        _, pin = stage(db)
        assert N["apply_window"](db, "delta", pin) == "applied"
        assert N["apply_window"](db, "delta", pin) == "duplicate"
        expect = dict(INITIAL)
        expect[A] = "replacement"
        del expect[B]
        N["check"](db, expect, D3)
        emit("valid_stage_and_duplicate", verdict="PASS")
    finally:
        db.close()

    def control(name, mutate, reason):
        db = N["connect"](root / (name + ".sqlite"))
        try:
            seed(db)
            _, pin = stage(db)
            with db:
                mutate(db)
            reject(db, lambda: N["setup"](db), reason)
            reject(db, lambda: N["apply_window"](db, "delta", pin), reason)
            emit(name, verdict="PASS", controlled_refusals=2)
        finally:
            db.close()

    control("applied_flag_without_publication",
            lambda db: db.execute("UPDATE captured_window SET applied=1 WHERE ref='delta'"),
            "state_integrity")
    control("advanced_watermark_without_coverage",
            lambda db: db.execute("UPDATE watermark SET until_day=?", (D3,)), "state_integrity")
    control("version_row_drift",
            lambda db: db.execute("UPDATE versions SET value='drift' WHERE id=?", (A,)),
            "state_integrity")
    control("document_drift",
            lambda db: db.execute("UPDATE docs SET raw='drift' WHERE id=?", (A,)), "state_integrity")
    control("normalization_drift",
            lambda db: db.execute("UPDATE docs SET normalized='drift' WHERE id=?", (A,)), "state_integrity")
    control("fts_projection_drift",
            lambda db: db.execute("UPDATE lex SET body='drift' WHERE rowid=(SELECT rowid FROM docs WHERE id=?)", (A,)),
            "state_integrity")
    def malformed_retained(db):
        raw = '{"rows":[]}'
        db.execute("UPDATE captured_window SET payload=?,digest=? WHERE ref='initial'",
                   (raw, hashlib.sha256(raw.encode()).hexdigest()))
    control("rehashed_malformed_retained_receipt", malformed_retained, "capture_shape")
    control("stale_retained_digest",
            lambda db: db.execute("UPDATE captured_window SET digest=? WHERE ref='initial'", ("0"*64,)),
            "capture_integrity")
    emit("wave_p_state", verdict="PASS", external_provider=False)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        run(pathlib.Path(d))
