"""Read-only, bounded BCE CI observation pilot. No API client, credentials,
logs, retries, workflow dispatch or mutation. All observations are supplied
by the existing read-only capture surface. A successful CI run is never a
native TrueNAS result or execution grant.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

REPO = "mark-e-deyoung/bitmagnet-concept-explorer"
BRANCH = "qualification/bce-r083-fixture-seed-measurement-20261211"
STAGED = "staged/bce-r083-fixture-seed-measurement-20261211"
PARENT = "26ee3d356046c6067bfa4b74a772b82bb2e06cb8"
HEAD = "d9b59e5ca0f9f1fc063e695f3af34fc95bad098d"
RUN = 48769168803
JOB = 149928550384
WORKFLOW = ".github/workflows/r083-frozen-seed-measurement.yml"
ARTIFACT = 16513957817
ZIP_HASH = "581cbcc7ebb7b8b8b8032ef32b38bddd23ea6a01c9f50f1c6003a7047384f9d0"
RECEIPT_HASH = "10127aa456aaa47725593a99414e1aa0dbfe80d7952c83f85d937563e53fb1b6"
STEPS = {
    "Fetch exact control and prior resource receipt": "INPUT_CUSTODY",
    "Exercise pinned seeder with exact control, no network and retained bytes": "SEED_RUNTIME",
    "Run actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02": "EVIDENCE_UPLOAD",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def strict_json(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, "duplicate JSON key")
            result[k] = v
        return result

    def reject_constant(value):
        raise ValueError("nonfinite JSON value")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject_constant)


def ref_sha(doc, name):
    require(isinstance(doc, dict) and doc.get("ref") == "refs/heads/" + name,
            "ref identity mismatch")
    row = doc.get("object")
    require(isinstance(row, dict) and row.get("type") == "commit",
            "ref is not a commit")
    value = row.get("sha")
    require(isinstance(value, str) and len(value) == 40 and
            all(c in "0123456789abcdef" for c in value), "invalid ref SHA")
    return value


def result(state, **extra):
    return {"schema": "bce-ci-observation/v1", "state": state,
            "expected_source": HEAD, "native_F2_F6": "NOT_RUN",
            "retry_authorized": False, "mutation_authorized": False,
            "native_launch_authorized": False, "release_admitted": False,
            **extra}


def verify_seed_receipt(raw):
    require(type(raw) is bytes and len(raw) == 1302 and sha(raw) == ZIP_HASH,
            "seed artifact bytes drift")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        require(len(members) == 1 and members[0].filename == "seed-receipt.json" and
                0 < members[0].file_size <= 32768, "seed receipt inventory")
        body = archive.read(members[0])
    require(sha(body) == RECEIPT_HASH, "seed receipt member drift")
    doc = strict_json(body)
    require(isinstance(doc, dict) and doc.get("classification") ==
            "RUNNER_SEED_MEASURED_NOT_ADMITTED" and doc.get("native_F2_F6") == "NOT_RUN" and
            doc.get("provider_registered") is False and doc.get("release_admitted") is False and
            doc.get("native_resource_admission_inferred") is False,
            "seed receipt scope drift")
    for key in ("network_none", "actual_readonly_rootfs", "fixture_permissions_and_bytes_verified",
                "preexisting_seed_refused_without_file_drift", "owned_container_absent",
                "owned_fixture_directory_absent", "owned_compose_file_absent"):
        require(doc.get(key) is True, "seed receipt effect or retirement not observed")
    return RECEIPT_HASH


def observe(ref, staged, run=None, jobs=None, artifacts=None, artifact_bytes=None):
    """Classify evidence, not the underlying cause or permission to act."""
    if ref is None:
        return result("REF_OBSERVATION_UNAVAILABLE")
    actual = ref_sha(ref, BRANCH)
    staged_exact = None if staged is None else ref_sha(staged, STAGED) == HEAD
    if actual != HEAD:
        return result("REF_NOT_ADVANCED" if actual == PARENT else "REF_DRIFT",
                      observed_ref_sha=actual, staged_exact=staged_exact)
    if run is None:
        return result("EXPECTED_REF_RUN_NOT_OBSERVED", staged_exact=staged_exact)
    require(isinstance(run, dict) and type(run.get("id")) is int and run["id"] == RUN and
            run.get("head_sha") == HEAD and run.get("head_branch") == BRANCH and
            run.get("path") == WORKFLOW and run.get("event") == "push" and
            type(run.get("run_attempt")) is int and run["run_attempt"] == 1 and
            isinstance(run.get("repository"), dict) and run["repository"].get("full_name") == REPO,
            "foreign run or attempt")
    status = run.get("status")
    if status in ("queued", "requested", "waiting", "pending", "in_progress"):
        require(run.get("conclusion") is None, "nonterminal run conclusion")
        return result("RUN_PENDING" if status != "in_progress" else "RUN_IN_PROGRESS", run_id=RUN)
    require(status == "completed", "unknown run state")
    if jobs is None:
        return result("RUN_TERMINAL_JOB_OBSERVATION_UNAVAILABLE", run_id=RUN)
    require(isinstance(jobs, dict) and jobs.get("total_count") == 1 and
            isinstance(jobs.get("jobs"), list) and len(jobs["jobs"]) == 1, "job inventory drift")
    job = jobs["jobs"][0]
    require(isinstance(job, dict) and job.get("name") == "seed" and
            type(job.get("id")) is int and job["id"] == JOB and
            job.get("run_id") == RUN and job.get("head_sha") == HEAD and
            type(job.get("run_attempt")) is int and job["run_attempt"] == 1 and
            job.get("status") == "completed", "foreign or nonterminal job")
    steps = job.get("steps")
    require(isinstance(steps, list) and len(steps) <= 64 and
            all(isinstance(s, dict) and type(s.get("number")) is int and s["number"] > 0
                for s in steps), "invalid step inventory")
    numbers = [s["number"] for s in steps]
    require(len(numbers) == len(set(numbers)), "duplicate step number")
    first = next((s for s in sorted(steps, key=lambda row: row["number"])
                  if s.get("conclusion") in ("failure", "cancelled", "timed_out")), None)
    if run.get("conclusion") != "success" or job.get("conclusion") != "success":
        return result("RUN_TERMINAL_NOT_SUCCESS", run_id=RUN, job_id=JOB,
                      first_failed_step=None if first is None else first["number"],
                      first_failed_stage=None if first is None else
                      STEPS.get(first.get("name"), "OTHER_JOB_STEP"))
    for name in STEPS:
        matching = [s for s in steps if s.get("name") == name]
        require(len(matching) == 1 and matching[0].get("status") == "completed" and
                matching[0].get("conclusion") == "success", "required step not verified")
    require(first is None, "contradictory successful job")
    if artifacts is None:
        return result("RUN_SUCCESS_ARTIFACT_OBSERVATION_UNAVAILABLE", run_id=RUN, job_id=JOB)
    require(isinstance(artifacts, dict) and isinstance(artifacts.get("artifacts"), list),
            "artifact inventory unavailable")
    matching = [a for a in artifacts["artifacts"] if isinstance(a, dict) and a.get("id") == ARTIFACT]
    if not matching:
        return result("RUN_SUCCESS_EXPECTED_ARTIFACT_NOT_OBSERVED", run_id=RUN, job_id=JOB)
    require(len(matching) == 1, "ambiguous artifact")
    a = matching[0]
    require(a.get("name") == "r083-synthetic-seed-receipt" and
            a.get("digest") == "sha256:" + ZIP_HASH and a.get("size_in_bytes") == 1302 and
            type(a.get("expired")) is bool, "artifact metadata drift")
    if a["expired"]:
        return result("RUN_SUCCESS_ARTIFACT_EXPIRED", run_id=RUN, job_id=JOB, artifact_id=ARTIFACT)
    if artifact_bytes is None:
        return result("RUN_SUCCESS_ARTIFACT_BYTES_UNVERIFIED", run_id=RUN, job_id=JOB, artifact_id=ARTIFACT)
    member = verify_seed_receipt(artifact_bytes)
    return result("RUNNER_SEED_EVIDENCE_BYTES_VERIFIED", run_id=RUN, job_id=JOB,
                  artifact_id=ARTIFACT, zip_sha256=ZIP_HASH, member_sha256=member)


def main():
    directory = Path(sys.argv[1])
    def read(name):
        p = directory / name
        require(p.is_file() and 0 < p.stat().st_size <= 1024*1024, "capture size")
        return strict_json(p.read_bytes())
    raw = (directory / "seed.zip").read_bytes()
    receipt = observe(read("ref.json"), read("staged.json"), read("run.json"),
                      read("jobs.json"), read("artifacts.json"), raw)
    require(receipt["state"] == "RUNNER_SEED_EVIDENCE_BYTES_VERIFIED", "incomplete live observation")
    (directory / "diagnostic-receipt.json").write_text(json.dumps(receipt, sort_keys=True, indent=2)+"\n")
    print("BCE_READBACK_SENSOR",json.dumps(receipt,sort_keys=True))


if __name__ == "__main__":
    main()
