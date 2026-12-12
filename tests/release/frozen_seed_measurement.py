"""Execute only the frozen public synthetic seeder in a disposable GHA runner.

No TrueNAS connection, product runtime, private content or native admission.
The native source mount is lowered to one newly created runner-local directory.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import zipfile

sys.path.insert(0, str(Path(os.environ["FOUNDRY_ROOT"]) / "tests/consumers/bce"))
import bce_native_control_input as control
import bce_native_consumer as bce

ROOT = Path(os.environ["BCE_SEED_ROOT"])
PROJECT = "bce-seed-r083-" + os.environ["GITHUB_RUN_ID"]
COMPOSE = ROOT.parent / (PROJECT + ".json")
RECEIPT = Path(os.environ["BCE_RECEIPT"])
CONTROL = Path(os.environ["BCE_CONTROL_ZIP"]).read_bytes()
PREVIOUS = Path(os.environ["BCE_RESOURCE_ZIP"]).read_bytes()


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def command(*args, check=True, data=None):
    return subprocess.run(list(args), input=data, capture_output=True,
                          check=check, timeout=120)


def docker(*args, check=True):
    return command("docker", *args, check=check)


def compose(*args, check=True):
    return docker("compose", "-p", PROJECT, "-f", str(COMPOSE), *args, check=check)


def previous_receipt():
    sha = lambda raw: hashlib.sha256(raw).hexdigest()
    require(len(PREVIOUS) == 1482 and sha(PREVIOUS) ==
            "74e92b6c6dd9f2defa7ba519e9cba9417e45aff61e1e9dbefae93cc4610d1d23",
            "previous resource ZIP identity drift")
    with zipfile.ZipFile(io.BytesIO(PREVIOUS)) as z:
        rows = z.infolist()
        require(len(rows) == 2 and all(not i.is_dir() and 0 < i.file_size <= 32768
                    for i in rows), "previous receipt inventory")
        docs = {Path(i.filename).name: z.read(i) for i in rows}
    require(set(docs) == {"archive-receipt.json", "runtime-receipt.json"},
            "previous receipt members")
    a = control.strict_object(docs["archive-receipt.json"])
    r = control.strict_object(docs["runtime-receipt.json"])
    for item in (a, r):
        require(item.get("source_sha") == bce.SOURCE and
                item.get("archive_sha256") == bce.ARCHIVE_SHA and
                item.get("image_config_id") == bce.IMAGE_ID and
                item.get("native_F2_F6") == "NOT_RUN" and
                item.get("release_admitted") is False, "previous frozen identity/scope")
    require(r.get("resource_classification") == "HOSTED_DOCKER_MEASURED_NOT_ADMITTED" and
            r.get("native_guest_headroom_observed") is False and
            r.get("native_resource_admission_inferred") is False and
            r.get("phases") == control.PHASES, "previous resource scope")
    metrics = r["running_phase_measurements"]
    require([m["phase"] for m in metrics] == ["created","started","updated","rolled_back","reinstalled"]
            and all(type(m["sample_count"]) is int and m["sample_count"] == 6 and
                    m["effective_memory_limit_bytes"] == 268435456 and
                    0 < m["maximum_sample_current_bytes"] <= m["maximum_observed_lifetime_peak_bytes"]
                    <= m["effective_memory_limit_bytes"] for m in metrics),
            "previous sample shape")
    require(max(m["maximum_observed_lifetime_peak_bytes"] for m in metrics) == 4648960 and
            max(m["maximum_sample_current_bytes"] for m in metrics) == 3010560,
            "previous metric identity")
    return {"artifact":16512706119, "zip_sha256":sha(PREVIOUS),
            "member_sha256":{k:sha(v) for k,v in sorted(docs.items())},
            "classification":"HOSTED_DOCKER_MEASURED_NOT_ADMITTED"}


def stat_files(graph):
    result = []
    for name, expected in (("graph.json", graph),
                           ("password", (control.SYNTHETIC_PASSWORD+"\n").encode())):
        path = ROOT / name
        row = json.loads(command("sudo", "python3", "-c",
            "import json,os,sys; s=os.lstat(sys.argv[1]); print(json.dumps([s.st_dev,s.st_ino,s.st_uid,s.st_gid,s.st_mode,s.st_size,s.st_nlink]))",
            str(path)).stdout)
        require(row[2:] == [65532,65532,0o100400,len(expected),1],
                "fixture file ownership/mode/link/size mismatch")
        command("sudo", "cmp", "-s", str(path), "-", data=expected)
        result.append(row)
    return result


def container():
    cid = compose("ps", "-aq", "seed").stdout.decode().strip()
    require(len(cid) >= 12 and all(c in "0123456789abcdef" for c in cid), "seed identity missing")
    row = json.loads(docker("inspect", cid).stdout)[0]
    labels = row["Config"]["Labels"]
    require(labels.get("com.docker.compose.project") == PROJECT and
            labels.get("org.sempersupra.rdte.owner") == bce.OWNER, "foreign seed container")
    return row


def verify_runtime(row, image_id):
    require(row["Image"] == image_id and row["Config"]["User"] == "65532:65532",
            "seed image/user drift")
    host = row["HostConfig"]
    require(host["ReadonlyRootfs"] is True and host["NetworkMode"] == "none" and
            host["Memory"] == control.SEED_MEMORY and host["PidsLimit"] == control.SEED_PIDS and
            "ALL" in host["CapDrop"] and "no-new-privileges:true" in host["SecurityOpt"] and
            not host.get("PortBindings"), "seed runtime boundary drift")
    mounts = row["Mounts"]
    require(len(mounts) == 1 and mounts[0]["Type"] == "bind" and mounts[0]["RW"] is True and
            mounts[0]["Source"] == str(ROOT) and mounts[0]["Destination"] == "/seed",
            "seed mount drift")


def measurements(row):
    cid, pid = row["Id"], row["State"]["Pid"]
    require(type(pid) is int and pid > 0, "missing running seed pid")
    group = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    paths = [line[3:] for line in group if line.startswith("0::")]
    require(len(paths) == 1 and paths[0].startswith("/") and
            ".." not in Path(paths[0]).parts and cid in paths[0], "unbound seed cgroup")
    base = Path("/sys/fs/cgroup").resolve(strict=True)
    cg = (base / paths[0].lstrip("/")).resolve(strict=True)
    require(cg.is_relative_to(base) and cid in cg.as_posix(), "foreign seed cgroup")
    def metric(name):
        require(name in ("memory.max","memory.current","memory.peak","pids.max"), "metric not admitted")
        raw = (cg/name).read_text().strip()
        require(raw.isascii() and raw.isdecimal(), "invalid cgroup metric")
        return int(raw)
    require(metric("memory.max") == control.SEED_MEMORY and metric("pids.max") == control.SEED_PIDS,
            "effective seed limits drift")
    started = time.monotonic()
    samples = []
    for _ in range(6):
        current, peak = metric("memory.current"), metric("memory.peak")
        require(0 < current <= peak <= control.SEED_MEMORY, "inconsistent seed memory")
        samples.append((current,peak))
        time.sleep(0.2)
    same = container()
    require(same["Id"] == cid and same["State"]["Pid"] == pid and same["State"]["Running"] is True and
            Path(f"/proc/{pid}/cgroup").read_text().splitlines() == group, "seed changed during measurement")
    return {"sample_count":6, "effective_memory_limit_bytes":control.SEED_MEMORY,
            "effective_pids_limit":control.SEED_PIDS,
            "maximum_sample_current_bytes":max(s[0] for s in samples),
            "maximum_observed_lifetime_peak_bytes":max(s[1] for s in samples),
            "elapsed_seconds":round(time.monotonic()-started,6)}


def project_absent():
    return not docker("ps","-aq","--filter","label=com.docker.compose.project="+PROJECT).stdout.strip()


def main():
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("GITHUB_REPOSITORY") == "mark-e-deyoung/bitmagnet-concept-explorer",
            "runner-only experiment")
    prior = previous_receipt()
    preparation = control.prepare(CONTROL)
    _, graph = control.read_control_zip(CONTROL)
    plan = control.seed_compose(CONTROL)
    require(project_absent() and not COMPOSE.exists(), "preexisting owned project")
    require(ROOT.is_dir() and not ROOT.is_symlink() and ROOT.parent == Path(os.environ["RUNNER_TEMP"]),
            "unexpected runner seed root")
    service = plan["services"]["seed"]
    require(service["volumes"][0]["source"] == bce.MOUNT, "native seed source drift")
    service["volumes"][0]["source"] = str(ROOT)
    COMPOSE.write_text(json.dumps(plan))
    existing = docker("image","inspect",control.SEED_IMAGE,check=False).returncode == 0
    created = False
    try:
        docker("pull",control.SEED_IMAGE)
        image = json.loads(docker("image","inspect",control.SEED_IMAGE).stdout)[0]
        require(any(ref.endswith("@"+control.SEED_IMAGE.split("@")[1]) for ref in image["RepoDigests"]),
                "seed pinned image digest not observed")
        docker("compose","-p",PROJECT,"-f",str(COMPOSE),"config","--quiet")
        started = time.monotonic()
        created = True
        compose("up","-d","--pull","never")
        deadline = time.monotonic()+30
        baseline = None
        while time.monotonic() < deadline:
            row = container()
            if row["State"]["Status"] == "exited":
                raise RuntimeError("seed exited before fixture ready")
            try:
                baseline = stat_files(graph)
                break
            except subprocess.CalledProcessError:
                time.sleep(0.2)
        require(baseline is not None, "seed not ready")
        readiness = round(time.monotonic()-started,6)
        row = container()
        require(row["State"]["Running"] is True, "seed not running")
        verify_runtime(row,image["Id"])
        observed = measurements(row)
        compose("down")
        require(project_absent() and stat_files(graph) == baseline, "seed retirement changed files")
        # A second seed against the same owned synthetic files must refuse
        # and leave both files unchanged, rather than silently overwrite.
        compose("up","-d","--pull","never")
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            row = container()
            if row["State"]["Status"] == "exited":
                break
            time.sleep(0.2)
        require(row["State"]["Status"] == "exited" and row["State"]["ExitCode"] != 0,
                "preexisting seed not refused")
        require(stat_files(graph) == baseline, "refusal changed retained fixture")
        compose("down")
        require(project_absent(), "seed project residue")
        receipt = {"classification":"RUNNER_SEED_MEASURED_NOT_ADMITTED",
                   "source_sha":bce.SOURCE, "control_sha256":control.CONTROL_SHA,
                   "graph_sha256":control.GRAPH_SHA, "seed_image":control.SEED_IMAGE,
                   "seed_image_config_id":image["Id"], "actual_readonly_rootfs":True,
                   "runtime_user":"65532:65532","network_none":True,
                   "fixture_permissions_and_bytes_verified":True,
                   "preexisting_seed_refused_without_file_drift":True,
                   "owned_container_absent":True,"seed_ready_elapsed_seconds":readiness,
                   "resource_measurement":observed,"previous_resource_receipt":prior,
                   "preparation":preparation,"native_F2_F6":"NOT_RUN",
                   "provider_registered":False,"release_admitted":False,
                   "native_resource_admission_inferred":False}
        RECEIPT.write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
        print("BCE_FIXED_SEED_RUNNER_VERIFIED",json.dumps({
            "seed_ready_elapsed_seconds":readiness,"resource_measurement":observed,
            "previous_resource_receipt":prior},sort_keys=True))
    finally:
        if created:
            compose("down",check=False)
        require(project_absent(),"owned seed container remains")
        if not existing:
            docker("image","rm",control.SEED_IMAGE)
            require(docker("image","inspect",control.SEED_IMAGE,check=False).returncode != 0,
                    "owned seed image reference remains")
        COMPOSE.unlink()
    receipt = json.loads(RECEIPT.read_text())
    receipt.update(owned_seed_image_reference_retired=not existing,
                   seed_image_preexisting=existing, owned_compose_file_absent=not COMPOSE.exists())
    RECEIPT.write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")


if __name__ == "__main__":
    main()
