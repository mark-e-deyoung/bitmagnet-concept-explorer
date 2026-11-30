"""Strict fixture receipt admission and independent counterexamples.
Research only: no crawler, index or product modification. No network.
"""
import collections
import copy
import json
import pathlib
import subprocess
import sys
import tempfile

R1_EXPECTED = {"/robots.txt": [200], "/": [200], "/a": [200], "/b": [200], "/retry": [503, 200]}
LANGS = {"public domain": "en", "gemeinfrei": "de", "สาธารณสมบัติ": "th",
         "著作権": "ja", "公共领域": "zh", "impossible sentinel": None}
CORPUS = {f"{lang}-{i:03d}" for lang in LANGS.values() if lang for i in range(200)}

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def admit_r1(rows):
    actual = collections.defaultdict(list)
    for row in rows:
        require(type(row.get("status")) is int, "invalid status")
        require(row.get("path") in R1_EXPECTED, "unexpected path")
        actual[row["path"]].append(row["status"])
    require(dict(actual) == R1_EXPECTED, "missing/excess request or wrong status sequence")

def admit_r4(rows):
    seen = set()
    for row in rows:
        term = row.get("term")
        require(term in LANGS and term not in seen, "unexpected/duplicate term")
        seen.add(term)
        ids = row.get("ids")
        require(isinstance(ids, list) and all(isinstance(i, str) and i in CORPUS for i in ids), "invalid or foreign ID")
        require(len(ids) == len(set(ids)), "duplicate result ID")
        require(LANGS[term] is not None or not ids, "impossible sentinel returned a result")
    require(seen == set(LANGS), "missing term")

def run_old(script, rows):
    with tempfile.TemporaryDirectory() as folder:
        receipt = pathlib.Path(folder) / "receipt.jsonl"
        receipt.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
        return subprocess.run([sys.executable, str(script), str(receipt)],
                              capture_output=True, text=True, timeout=10).returncode == 0

def verify(script, validator, name, rows, old_expected, new_expected):
    old = run_old(script, rows)
    try:
        validator(rows)
        new, reason = True, ""
    except ValueError as exc:
        new, reason = False, str(exc)
    print(json.dumps({"control": name, "legacy_accepts": old, "strict_accepts": new, "reason": reason}), flush=True)
    require(old == old_expected and new == new_expected, "unexpected control result: " + name)

def r1(script):
    baseline = [{"path": path, "status": status} for path, statuses in R1_EXPECTED.items() for status in statuses]
    verify(script, admit_r1, "baseline", baseline, True, True)
    verify(script, admit_r1, "unexpected 404", baseline + [{"path": "/unexpected", "status": 404}], True, False)
    verify(script, admit_r1, "missing robots", [r for r in baseline if r["path"] != "/robots.txt"], True, False)
    verify(script, admit_r1, "duplicate robots", baseline + [baseline[0]], True, False)
    verify(script, admit_r1, "blocked request", baseline + [{"path": "/blocked", "status": 200}], False, False)
    verify(script, admit_r1, "missing required page", [r for r in baseline if r["path"] != "/a"], False, False)
    verify(script, admit_r1, "retry exhausted", baseline[:-1], False, False)

def r4(script):
    baseline = [{"term": term, "ids": [f"{lang}-{i:03d}" for i in range(200)] if lang else []} for term, lang in LANGS.items()]
    verify(script, admit_r4, "baseline", baseline, True, True)
    x = copy.deepcopy(baseline); x[-1]["ids"] = ["en-000"]
    verify(script, admit_r4, "false positive sentinel", x, True, False)
    x = copy.deepcopy(baseline); x[0]["ids"] = ["foreign-000"]
    verify(script, admit_r4, "foreign result identity", x, True, False)
    x = copy.deepcopy(baseline); x[0]["ids"] += ["en-000"]
    verify(script, admit_r4, "duplicate result", x, False, False)
    verify(script, admit_r4, "missing term", baseline[:-1], False, False)
    x = copy.deepcopy(baseline); x[2]["ids"] = []
    verify(script, admit_r4, "Thai zero recall is a measured quality failure not malformed evidence", x, True, True)
    x = copy.deepcopy(baseline); x[0]["ids"] = ["de-000"]
    verify(script, admit_r4, "wrong language is a measured retrieval error not malformed evidence", x, True, True)

if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("r1", "r4"):
        raise SystemExit("usage: audit.py r1|r4 path/to/pinned/legacy/checker.py")
    {"r1": r1, "r4": r4}[sys.argv[1]](pathlib.Path(sys.argv[2]))
