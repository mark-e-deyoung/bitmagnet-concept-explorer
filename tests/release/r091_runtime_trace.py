"""Canonical Foundry telemetry on the existing R090 hosted BCE qualification.

Use the shared pinned emitter, receiver and journal; no parallel state reducer.
The worker is the actual qualification harness, not the BCE server process.
The observer pulses only after completed owned kernel captures. These are
explicit hosted fixture identities, not native AD grants or native telemetry.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import r090_kernel_runtime_witness as kernel
import bce_native_consumer as bce

SHARED = "add46309865bb630c5ab273fffe8a5576b89b615"
POLICY = {"log_level":"warning","log_interval_s":2,"event_detail":"minimal",
          "event_interval_s":3,"heartbeat_interval_s":1,"heartbeat_detail":"detailed",
          "stale_after_s":3}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(row):
    return json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def source_head(path):
    return subprocess.run(["git","-C",str(path),"rev-parse","HEAD"],check=True,
                          capture_output=True,text=True,timeout=10).stdout.strip()


def ids(run,attempt,source):
    # Derive stable hosted fixture operation/trace for the actual GHA run;
    # attempt and assignment change across reruns. No AD identity is inferred.
    key = "bce-r091-hosted-fixture:"+run
    op = digest((key+":operation").encode())[:32]
    trace = digest((key+":trace").encode())[:32]
    attempt_id = digest((key+":"+attempt+":attempt").encode())[:32]
    assignment = digest((key+":"+attempt+":assignment").encode())[:32]
    clock = uuid.uuid4().hex
    target = digest(canonical({"venue":"public_hosted_runner","image_config_id":bce.IMAGE_ID,
                               "source_sha":bce.SOURCE,"archive_sha256":bce.ARCHIVE_SHA}))
    common = dict(operation_id=op,attempt_id=attempt_id,assignment_id=assignment,
                  clock_domain_id=clock,trace_id=trace,source_sha=source,target_sha256=target)
    worker = dict(common,incarnation_id=uuid.uuid4().hex,span_id=uuid.uuid4().hex[:16],
                  parent_span_id=None,component="executor",role="worker")
    observer = dict(common,incarnation_id=uuid.uuid4().hex,span_id=uuid.uuid4().hex[:16],
                    parent_span_id=worker["span_id"],component="observer",role="observer")
    return [worker,observer]


class RuntimeTrace:
    def __init__(self, path, contexts, policy, ev, j):
        self.path,self.contexts,self.policy,self.ev,self.j = path,contexts,ev.validate_policy(policy),ev,j
        path.mkdir(mode=0o700,parents=False,exist_ok=False)
        self.journal_path=path/"operation-journal.jsonl"
        self.journal=j.Journal.create(self.journal_path,contexts,max_events=128,max_records=256,
                                      max_bytes=1024*1024)
        self.events=[]
        self.rows=[]
        self.worker=ev.Emitter(contexts[0],self.policy,self.sink)
        self.observer=ev.Emitter(contexts[1],self.policy,self.sink)

    def sink(self,line):
        raw=line.encode()
        result=self.journal.ingest(raw,time.monotonic_ns(),delivery="live")
        require(result["disposition"]=="ACCEPTED","live fixture journal refusal")
        self.events.append(raw)

    def begin(self):
        self.worker.event("started","runtime_realization",outcome="started")
        self.worker.heartbeat("runtime_realization")
        # Independent controls: low-severity log and optional sample should
        # be suppressed under the selected fixture policy, not mandatory events.
        require(self.worker.log("runtime_realization","debug","observation") is False,
                "selected log policy did not suppress")
        require(self.worker.sample("runtime_realization","observation") is False,
                "selected event policy did not suppress")
        self.worker.event("phase_enter","runtime_realization",outcome="started")

    def checkpoint(self,row):
        require(row["phase"]==("created","started")[len(self.rows)] and len(self.rows)<2,
                "unexpected actual kernel checkpoint")
        # Each digest is backed by the exact canonical row retained below.
        self.rows.append(dict(row))
        sha=digest(canonical(row))
        self.worker.event("progress","qualification",code="checkpoint",evidence_sha256=sha)
        self.worker.heartbeat("qualification")
        if len(self.rows)==1:
            self.observer.event("started","qualification",outcome="started")
        self.observer.event("evidence","qualification",code="observation",evidence_sha256=sha)
        self.observer.heartbeat("qualification")

    def finish(self,result):
        require(len(self.rows)==2 and self.rows==result["running_phase_measurements"],
                "actual runtime checkpoints missing")
        retirement={k:result[k] for k in ("container_absent","retained_fixture_match",
                  "original_pidfd_exit_observed","restarted_pidfd_exit_observed")}
        require(all(v is True for v in retirement.values()),"owned process retirement witness missing")
        proof={"measurements":self.rows,"retirement":retirement}
        proof_raw=canonical(proof)
        (self.path/"trace-evidence.json").write_bytes(proof_raw+b"\n")
        # Retirement is only the owned runner process/container observation;
        # image/directory cleanup occurs afterward in the existing workflow.
        sha=digest(canonical(retirement))
        self.observer.event("retirement","retirement",outcome="verified",code="observation",
                            evidence_sha256=sha)
        self.worker.event("verification","qualification",outcome="verified",evidence_sha256=digest(proof_raw))
        self.worker.event("retirement","retirement",outcome="verified",evidence_sha256=sha)
        # Deliver an exact duplicate pulse before either terminal event. It
        # is retained as a distinct arrival, but never refreshes live ages.
        pulse=next(raw for raw in self.events if json.loads(raw)["event"]=="observer_heartbeat")
        before=self.journal.project(time.monotonic_ns())
        duplicate=self.journal.ingest(pulse,time.monotonic_ns(),delivery="replay")
        after=self.journal.project(time.monotonic_ns())
        require(duplicate["disposition"]=="DUPLICATE","historical duplicate not preserved")
        before_observer=next(s for s in before["streams"] if s["role"]=="observer")
        after_observer=next(s for s in after["streams"] if s["role"]=="observer")
        require(after_observer["heartbeat_age_ns"]>=before_observer["heartbeat_age_ns"],
                "historical duplicate refreshed liveness")
        self.observer.event("terminal","retirement",outcome="completed",evidence_sha256=sha)
        self.worker.event("terminal","reconciliation",outcome="completed",evidence_sha256=digest(proof_raw))
        live=self.journal.project(time.monotonic_ns())
        cursor=self.journal.cursor()
        self.journal.close()
        # This locally held cursor is an explicit test anchor, not external
        # production custody. Reopen exact prefix as historical replay.
        with self.j.Journal.resume(self.journal_path,self.contexts,cursor) as replay:
            historical=replay.project(time.monotonic_ns())
            require(all(s["heartbeat_age_ns"] is None and s["progress_age_ns"] is None
                        and s["continuity"]=="CONTIGUOUS" and s["execution_outcome"]=="completed"
                        for s in historical["streams"]),"historical replay projection drift")
            require(all(s["execution_outcome"]=="completed" and s["continuity"]=="CONTIGUOUS"
                        for s in live["streams"]),"live stream incomplete")
            for projection in (live,historical):
                require(all(projection[k] is False for k in ("origin_attested","effects_verified",
                           "admission_inferred","retry_authorized")),"trace authority promoted")
            pages=[]
            after_cursor=None
            while True:
                page=replay.timeline(after=after_cursor,through=cursor,limit=5)
                pages.extend(page["records"])
                if not page["has_more"]:
                    break
                after_cursor=page["next_cursor"]
                require(len(pages)<256,"timeline paging bound")
            require([r["ordinal"] for r in pages]==list(range(1,cursor["records"]+1)),
                    "timeline record inventory drift")
            require(sum(r["disposition"]=="DUPLICATE" for r in pages)==1 and
                    all(r["disposition"] in ("ACCEPTED","DUPLICATE") for r in pages),
                    "timeline arrival dispositions")
            require(sum(r["event"]["event"]=="progress" for r in pages)==2 and
                    sum(r["event"]["event"]=="evidence" for r in pages)==2 and
                    sum(r["event"]["event"]=="terminal" for r in pages)==2,
                    "mandatory actual progress/evidence/terminal events missing")
        decoded=[json.loads(raw) for raw in self.events]
        require(not any(row["event"] in ("admission","dispatch","policy_changed") for row in decoded),
                "hosted fixture fabricated authority or policy grant")
        require(sum(row["suppressed_since_last_event"]["log"] for row in decoded)>=1 and
                sum(row["suppressed_since_last_event"]["sample"] for row in decoded)>=1,
                "suppression not visible")
        summary={"classification":"HOSTED_RUNTIME_TRACE_CUSTODY_MATCH",
                 "venue":"public_hosted_runner","shared_foundry_source_sha":SHARED,
                 "contexts":self.contexts,"policy":self.policy,
                 "journal_sha256":digest(self.journal_path.read_bytes()),"cursor":cursor,
                 "evidence_sha256":digest(proof_raw),"event_count":len(self.events),
                 "arrival_count":len(pages),"duplicate_arrivals":1,
                 "worker_pulses":sum(row["event"]=="worker_heartbeat" for row in decoded),
                 "observer_pulses":sum(row["event"]=="observer_heartbeat" for row in decoded),
                 "progress_checkpoints":2,"historical_replay_renews_freshness":False,
                 "live_projection":live,"historical_projection":historical,
                 "fixture_cursor_anchor_only":True,"admission_inferred":False,
                 "native_execution_proven":False,"native_F2_F6":"NOT_RUN",
                 "release_admitted":False}
        require(summary["worker_pulses"]>0 and summary["observer_pulses"]>0,"actual pulses missing")
        (self.path/"trace-receipt.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n")
        print("R091_HOSTED_RUNTIME_TRACE_CUSTODY_MATCH",json.dumps({
              k:summary[k] for k in ("event_count","arrival_count","worker_pulses","observer_pulses",
                                     "progress_checkpoints","duplicate_arrivals")},sort_keys=True))

    def close(self):
        self.journal.close()


def main():
    shared=Path(os.environ["BCE_SHARED_FOUNDRY_ROOT"]).resolve(strict=True)
    require(source_head(shared)==SHARED,"shared Foundry source drift")
    sys.path.insert(0,str(shared/"tools"))
    import foundry_operation_events as ev
    import foundry_operation_journal as j
    source=os.environ["GITHUB_SHA"]
    require(source_head(Path.cwd())==source and ev.hexid(source,40),"fixture source drift")
    run,attempt=os.environ["GITHUB_RUN_ID"],os.environ["GITHUB_RUN_ATTEMPT"]
    require(run.isascii() and run.isdecimal() and attempt.isascii() and attempt.isdecimal(),
            "actual run/attempt identity required")
    policy=json.loads(os.environ.get("BCE_TRACE_POLICY",json.dumps(POLICY)))
    session=RuntimeTrace(Path(os.environ["BCE_TRACE_DIR"]),ids(run,attempt,source),policy,ev,j)
    try:
        session.begin()
        result=kernel.main(trace=session)
        session.finish(result)
    finally:
        session.close()


if __name__=="__main__":
    main()
