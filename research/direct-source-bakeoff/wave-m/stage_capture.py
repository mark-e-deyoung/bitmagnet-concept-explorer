"""Synthetic-only exact Wave K staging witness; no external source access or publication."""
import hashlib
import json
import pathlib
import runpy
import sys
import threading
from http.server import ThreadingHTTPServer

K_PATH = pathlib.Path(__file__).resolve().parents[1] / "wave-k" / "oai_pmh.py"
K = runpy.run_path(str(K_PATH))
S = K["S"]
D1, D2, D3, D5 = (K[name] for name in ("D1", "D2", "D3", "D5"))
A, B, C, D, E = (K[name] for name in "ABCDE")
server = ThreadingHTTPServer(("127.0.0.1", 0), K["Server"])
S.base = "http://127.0.0.1:" + str(server.server_port) + "/oai"
worker = threading.Thread(target=server.serve_forever, daemon=True)
worker.start()
captures = []


def emit(mode, start, end, expected, pages, restarts):
    S.mode = mode
    S.calls = []
    actual, p, r = K["stage"](S.base, start, end)
    assert (actual, p, r) == (expected, pages, restarts)
    rows = [{"identifier": key, "datestamp": stamp, "title": title}
            for key, (stamp, title) in sorted(actual.items())]
    captures.append({"case": mode, "window_start": start, "window_end": end,
                     "outcome": "completed", "rows": rows, "pages": p, "restarts": r,
                     "requests": len(S.calls)})
    print(json.dumps({"case": mode, "rows": len(rows), "pages": p, "restarts": r,
                      "requests": len(S.calls), "verdict": "PASS"}), flush=True)


def refuse(mode, reason):
    S.mode = mode
    S.calls = []
    try:
        K["stage"](S.base, D2, D3)
    except K["Rejected"] as exc:
        assert str(exc) == reason, (mode, str(exc), reason)
    else:
        raise AssertionError("unexpected completed stage")
    captures.append({"case": mode, "window_start": D2, "window_end": D3,
                     "outcome": "failed", "rows": [], "reason": reason,
                     "requests": len(S.calls)})
    print(json.dumps({"case": mode, "verdict": "EXPECTED_REFUSAL", "reason": reason}), flush=True)


try:
    K["identify"](S.base)
    emit("initial", D1, D1, {A: (D1, "old Café"), B: (D1, "delete this Thai ภาษาไทย"),
                              E: (D1, "unchanged sentinel")}, 1, 0)
    S.expired_once = False
    emit("delta", D2, D3, {A: (D2, "new Café"), B: (D2, None),
                           C: (D3, "new 著作権"), D: (D3, None)}, 2, 1)
    assert captures[-1]["requests"] == 4
    emit("empty", D5, D5, {}, 1, 0)
    refuse("mid_empty", "noRecordsMatch")
    refuse("cycle", "token_cycle_or_bound")
    refuse("bad_deleted", "deleted_metadata")
    refuse("out_of_window", "out_of_window")
    refuse("bad_xml", "xml_bound_or_dtd")
    out = pathlib.Path(sys.argv[2])
    raw = json.dumps({"scope": "generated_loopback_only", "donor_git_blob": "6f9baa927a2eede1001f75569916463ba89a011c",
                      "captures": captures}, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False).encode("utf-8")
    out.write_bytes(raw)
    print(json.dumps({"verdict": "PASS", "cases": len(captures),
                      "capture_sha256": hashlib.sha256(raw).hexdigest(),
                      "capture_bytes": len(raw), "native_external_provider": False}), flush=True)
finally:
    server.shutdown()
    server.server_close()
    worker.join(5)
