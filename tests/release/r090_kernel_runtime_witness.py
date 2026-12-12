"""Independent actual Linux kernel witness on the frozen public runner fixture.

Reuse the R082 creation, ownership, retention and resource oracle. Read only
the owned container process and its cgroup, not arbitrary host processes.
No TrueNAS guest, native middleware evidence, native admission or raw procfs
data retained. Run only on an owned disposable public hosted runner.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import select
import stat
import time

import frozen_runtime_resource_observer as donor
import bce_native_consumer as bce
import bce_native_http_readback as http
import bce_native_observer as observer

REQUIRED_UID = 65532
MEMORY = 268435456
PIDS = 64
CID = re.compile(r"[0-9a-f]{64}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def bounded_proc(dir_fd, name):
    require(name in {"stat","status","cgroup","mountinfo"}, "procfs inventory refused")
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd), "rb") as f:
        raw = f.read(1024*1024+1)
    require(0 < len(raw) <= 1024*1024, "procfs size bound")
    return raw.decode("utf-8")


def start_ticks(dir_fd):
    raw = bounded_proc(dir_fd,"stat")
    fields = raw.rsplit(")",1)[1].split()
    require(len(fields) >= 20 and fields[19].isascii() and fields[19].isdecimal(),
            "process start identity unavailable")
    return int(fields[19])


def exited(pidfd, timeout_ms=0):
    poll = select.poll()
    poll.register(pidfd,select.POLLIN)
    result = poll.poll(timeout_ms)
    if not result:
        return False
    require(len(result)==1 and result[0][0]==pidfd and bool(result[0][1] & select.POLLIN),
            "pidfd observation ambiguous")
    return True


def proc_status(dir_fd):
    fields = {}
    wanted = {"Uid","Gid","NoNewPrivs","CapEff","CapPrm","CapBnd"}
    for line in bounded_proc(dir_fd,"status").splitlines():
        key, sep, value = line.partition(":")
        if sep and key in wanted:
            require(key not in fields,"duplicate process status")
            fields[key]=value.split()
    require(set(fields)==wanted, "process status incomplete")
    for key in ("Uid","Gid"):
        require(fields[key]==[str(REQUIRED_UID)]*4,"effective process identity drift")
    require(fields["NoNewPrivs"]==["1"],"kernel no-new-privs absent")
    for key in ("CapEff","CapPrm","CapBnd"):
        require(len(fields[key])==1 and re.fullmatch(r"[0-9a-fA-F]+",fields[key][0])
                and int(fields[key][0],16)==0,"kernel capability drift")


def mounts(dir_fd):
    paths={"/":None,bce.AUTH_FILE:donor.ROOT/"password",
           bce.GRAPH_FILE:donor.ROOT/"graph.json"}
    rows={}
    for line in bounded_proc(dir_fd,"mountinfo").splitlines():
        fields=line.split()
        require(len(fields)>=10 and "-" in fields,"mountinfo shape")
        destination=fields[4]
        if destination not in paths:
            continue
        require(destination not in rows,"ambiguous scoped mount")
        options=fields[5].split(",")
        require("ro" in options and "rw" not in options,"kernel writable mount")
        rows[destination]=True
        if paths[destination] is not None:
            host=paths[destination].lstat()
            # /proc/<owned pid>/root is the actual process mount namespace.
            # Stat only the two fixed synthetic files; never read password bytes.
            realized=os.stat("root"+destination,dir_fd=dir_fd)
            require(stat.S_ISREG(host.st_mode) and stat.S_ISREG(realized.st_mode) and
                    (host.st_dev,host.st_ino)==(realized.st_dev,realized.st_ino) and
                    realized.st_uid==REQUIRED_UID and stat.S_IMODE(realized.st_mode)==0o400,
                    "realized bind source identity drift")
    require(set(rows)==set(paths),"kernel mount inventory incomplete")


def group(dir_fd,cid):
    lines=bounded_proc(dir_fd,"cgroup").splitlines()
    paths=[line[3:] for line in lines if line.startswith("0::")]
    require(len(paths)==1 and paths[0].startswith("/"),"cgroup v2 path unavailable")
    parts=Path(paths[0]).parts
    require(".." not in parts and any(p in (cid,"docker-"+cid+".scope") for p in parts),
            "unbound container cgroup")
    base=Path("/sys/fs/cgroup").resolve(strict=True)
    cg=(base/paths[0].lstrip("/")).resolve(strict=True)
    require(cg.is_relative_to(base) and cg.is_dir(),"cgroup outside owned hierarchy")
    return paths[0],cg


def metric(cg,name):
    require(name in {"memory.max","memory.current","memory.peak","pids.max","pids.current"},
            "cgroup metric refused")
    with (cg/name).open("r",encoding="ascii") as f:
        raw=f.read(64).strip()
    require(raw.isascii() and raw.isdecimal(),"finite cgroup metric required")
    return int(raw)


class OwnedProcess:
    def __init__(self):
        row=donor.inspect()
        self.cid=row["Id"]
        self.pid=row["State"]["Pid"]
        require(type(self.cid) is str and CID.fullmatch(self.cid) and
                type(self.pid) is int and self.pid>0 and row["State"]["Running"] is True and
                row["Image"]==bce.IMAGE_ID,"owned running container required")
        self.pidfd=os.pidfd_open(self.pid)
        self.dirfd=None
        try:
            self.dirfd=os.open("/proc/"+str(self.pid),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            self.ticks=start_ticks(self.dirfd)
            self.identity=hashlib.sha256((self.cid+":"+str(self.pid)+":"+str(self.ticks)).encode()).hexdigest()
            self.check()
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.dirfd is not None:
            os.close(self.dirfd)
            self.dirfd=None
        if self.pidfd is not None:
            os.close(self.pidfd)
            self.pidfd=None

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.close()

    def check(self):
        row=donor.inspect()
        require(not exited(self.pidfd) and row["Id"]==self.cid and row["State"]["Pid"]==self.pid
                and row["State"]["Running"] is True and row["Image"]==bce.IMAGE_ID and
                start_ticks(self.dirfd)==self.ticks,"process incarnation changed")

    def capture(self,phase):
        self.check()
        started=time.monotonic_ns()
        proc_status(self.dirfd)
        mounts(self.dirfd)
        path,cg=group(self.dirfd,self.cid)
        require(metric(cg,"memory.max")==MEMORY and metric(cg,"pids.max")==PIDS,
                "effective kernel resource limit drift")
        samples=[]
        for _ in range(6):
            current=metric(cg,"memory.current")
            peak=metric(cg,"memory.peak")
            pids=metric(cg,"pids.current")
            require(0<current<=peak<=MEMORY and 0<pids<=PIDS,"kernel resource observation invalid")
            samples.append((current,peak,pids))
            time.sleep(0.1)
        require(group(self.dirfd,self.cid)==(path,cg),"cgroup changed during observation")
        proc_status(self.dirfd)
        mounts(self.dirfd)
        self.check()
        return {"phase":phase,"process_incarnation_sha256":self.identity,
                "effective_uid_gid":"65532:65532","effective_no_new_privileges":True,
                "effective_capabilities_zero":True,"kernel_rootfs_readonly":True,
                "kernel_bind_mounts_readonly_and_source_match":True,
                "effective_memory_limit_bytes":MEMORY,"effective_pids_limit":PIDS,
                "maximum_sample_current_bytes":max(v[0] for v in samples),
                "maximum_observed_lifetime_peak_bytes":max(v[1] for v in samples),
                "maximum_sample_pids":max(v[2] for v in samples),
                "sample_count":len(samples),
                "duration_ms":round((time.monotonic_ns()-started)/1e6,3)}


def api():
    def forbidden(*_):
        raise RuntimeError("no native RPC in runner witness")
    channel=http.PhaseReadback(rpc=forbidden,middleware_port=18089,service_port=donor.PORT)
    result=observer.collect_api(channel.get,donor.GRAPH)
    require(result["authentication"]=="FIXTURE_POSITIVE_AND_NEGATIVE_MATCH" and
            result["graph_sha256"]==donor.GRAPH_SHA and
            result["external_integrations_configured"] is False,
            "actual BCE product HTTP oracle drift")


def main(trace=None):
    require(os.geteuid()==0 and os.environ.get("GITHUB_ACTIONS")=="true" and
            os.environ.get("GITHUB_REPOSITORY")=="mark-e-deyoung/bitmagnet-concept-explorer" and
            os.environ["GITHUB_RUN_ID"].isascii() and os.environ["GITHUB_RUN_ID"].isdecimal(),
            "owned public runner fixture only")
    require(donor.command("inspect",donor.NAME,check=False).returncode!=0,"preexisting container")
    baseline=donor.stat_identity()
    donor.create(1)
    cid=donor.runtime(1,baseline)
    api()
    with OwnedProcess() as original:
        require(original.cid==cid,"first container drift")
        a=original.capture("created")
        if trace is not None:
            trace.checkpoint(a)
        donor.command("stop",donor.NAME)
        row=donor.inspect()
        require(row["Id"]==cid and row["State"]["Running"] is False and
                row["State"]["Pid"]==0 and exited(original.pidfd,5000),
                "old process exit not independently observed")
        require(donor.stat_identity()==baseline,"retained files changed on stop")
        donor.command("start",donor.NAME)
        donor.ready()
        require(donor.runtime(1,baseline)==cid,"same container restart required")
        api()
        with OwnedProcess() as restarted:
            require(restarted.cid==cid and restarted.identity!=original.identity and
                    exited(original.pidfd),"restart incarnation not distinguished")
            b=restarted.capture("started")
            if trace is not None:
                trace.checkpoint(b)
            donor.remove_owned()
            require(exited(restarted.pidfd,5000) and exited(original.pidfd),
                    "owned process exit not observed after removal")
    require(donor.stat_identity()==baseline,"retained bytes/metadata drift after removal")
    require(donor.command("inspect",donor.NAME,check=False).returncode!=0,
            "owned container residue")
    result={"classification":"RUNNER_KERNEL_RUNTIME_WITNESS_MATCH",
            "source_sha":bce.SOURCE,"archive_sha256":bce.ARCHIVE_SHA,
            "image_config_id":bce.IMAGE_ID,"foundry_source_sha":"0dfbd464c28a116b5d250b3c2f0ed38e69b001d4",
            "graph_sha256":donor.GRAPH_SHA,"running_phase_measurements":[a,b],
            "actual_bce_http_oracle_matches":2,"same_container_restart":True,
            "distinct_process_incarnations":True,"original_pidfd_exit_observed":True,
            "restarted_pidfd_exit_observed":True,"container_absent":True,
            "retained_fixture_match":True,"native_guest_budget":"UNKNOWN",
            "native_guest_identity_verified":False,"native_execution_proven":False,
            "native_F2_F6":"NOT_RUN","provider_registered":False,
            "native_resource_admission_inferred":False,"release_admitted":False,
            "raw_procfs_or_inspect_retained":False}
    Path(os.environ["BCE_RECEIPT"]).write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("R090_ACTUAL_KERNEL_RUNTIME_AND_PIDFD_WITNESS_MATCH; native NOT_RUN")
    return result


if __name__=="__main__":
    main()
