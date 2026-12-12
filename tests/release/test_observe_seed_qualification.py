"""Offline generated metadata; no network, credentials or runtime control."""
import copy
import unittest
from unittest.mock import patch
import observe_seed_qualification as sensor


def ref(name, sha):
    return {"ref":"refs/heads/"+name,"object":{"type":"commit","sha":sha}}


def fixture():
    run = {"id":sensor.RUN,"head_sha":sensor.HEAD,"head_branch":sensor.BRANCH,
           "path":sensor.WORKFLOW,"event":"push","run_attempt":1,
           "repository":{"full_name":sensor.REPO},"status":"completed","conclusion":"success"}
    job = {"name":"seed","id":sensor.JOB,"run_id":sensor.RUN,"head_sha":sensor.HEAD,
           "run_attempt":1,"status":"completed","conclusion":"success",
           "steps":[{"number":i+1,"name":s,"status":"completed","conclusion":"success"}
                    for i,s in enumerate(sensor.STEPS)]}
    artifacts = {"artifacts":[{"id":sensor.ARTIFACT,"name":"r083-synthetic-seed-receipt",
        "digest":"sha256:"+sensor.ZIP_HASH,"size_in_bytes":1302,"expired":False}]}
    return ref(sensor.BRANCH,sensor.HEAD),ref(sensor.STAGED,sensor.HEAD),run,{"total_count":1,"jobs":[job]},artifacts


class ObservationTests(unittest.TestCase):
    def test_ref_and_run_absence_are_not_failures_or_retry_grants(self):
        r,s,*_ = fixture()
        cases = [(None,s,"REF_OBSERVATION_UNAVAILABLE"),
                 (ref(sensor.BRANCH,sensor.PARENT),s,"REF_NOT_ADVANCED"),
                 (ref(sensor.BRANCH,"a"*40),s,"REF_DRIFT"),
                 (r,s,"EXPECTED_REF_RUN_NOT_OBSERVED")]
        for actual,staged,expected in cases:
            got = sensor.observe(actual,staged)
            self.assertEqual(got["state"],expected)
            self.assertFalse(got["retry_authorized"])
            self.assertFalse(got["native_launch_authorized"])

    def test_run_pending_and_job_unavailable(self):
        r,s,run,j,a = fixture()
        for state in ("queued","in_progress"):
            run.update(status=state,conclusion=None)
            self.assertIn(sensor.observe(r,s,run)["state"],("RUN_PENDING","RUN_IN_PROGRESS"))
        run.update(status="completed",conclusion="success")
        self.assertEqual(sensor.observe(r,s,run)["state"],"RUN_TERMINAL_JOB_OBSERVATION_UNAVAILABLE")

    def test_first_failure_is_safe_stage_not_raw_log_or_root_cause(self):
        r,s,run,j,a = fixture()
        run["conclusion"] = j["jobs"][0]["conclusion"] = "failure"
        j["jobs"][0]["steps"][1]["conclusion"] = "failure"
        got = sensor.observe(r,s,run,j)
        self.assertEqual(got["first_failed_stage"],"SEED_RUNTIME")
        self.assertEqual(got["first_failed_step"],2)
        self.assertFalse(got["mutation_authorized"])

    def test_success_without_verified_bytes_stays_unverified(self):
        r,s,run,j,a = fixture()
        self.assertEqual(sensor.observe(r,s,run,j)["state"],"RUN_SUCCESS_ARTIFACT_OBSERVATION_UNAVAILABLE")
        self.assertEqual(sensor.observe(r,s,run,j,{"artifacts":[]})["state"],"RUN_SUCCESS_EXPECTED_ARTIFACT_NOT_OBSERVED")
        self.assertEqual(sensor.observe(r,s,run,j,a)["state"],"RUN_SUCCESS_ARTIFACT_BYTES_UNVERIFIED")
        with self.assertRaises(ValueError):
            sensor.observe(r,s,run,j,a,b"bad")
        a["artifacts"][0]["expired"] = True
        self.assertEqual(sensor.observe(r,s,run,j,a)["state"],"RUN_SUCCESS_ARTIFACT_EXPIRED")

    def test_mismatched_attempt_step_and_artifact_are_refused(self):
        for kind in ("attempt","sha","skip","artifact","duplicate"):
            r,s,run,j,a = fixture()
            if kind=="attempt": run["run_attempt"]=2
            if kind=="sha": run["head_sha"]="a"*40
            if kind=="skip": j["jobs"][0]["steps"][0]["conclusion"]="skipped"
            if kind=="artifact": a["artifacts"][0]["digest"]="sha256:"+"0"*64
            if kind=="duplicate": j["jobs"][0]["steps"].append(copy.deepcopy(j["jobs"][0]["steps"][0]))
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                sensor.observe(r,s,run,j,a)

    def test_verified_scope_never_grants_operation(self):
        with patch.object(sensor,"verify_seed_receipt",return_value=sensor.RECEIPT_HASH):
            got = sensor.observe(*fixture(),artifact_bytes=b"fixture")
        self.assertEqual(got["state"],"RUNNER_SEED_EVIDENCE_BYTES_VERIFIED")
        self.assertEqual(got["native_F2_F6"],"NOT_RUN")
        for key in ("retry_authorized","mutation_authorized","native_launch_authorized","release_admitted"):
            self.assertFalse(got[key])


if __name__ == "__main__":
    unittest.main()
