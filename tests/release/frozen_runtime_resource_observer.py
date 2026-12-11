"""Real frozen-image runner-only runtime witness; no TrueNAS or site access."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(os.environ["FOUNDRY_ROOT"]) / "tests/consumers/bce"))
import bce_native_observer as observer
import bce_native_consumer as bce

ROOT = Path(os.environ["BCE_RUNTIME_ROOT"])
NAME = "rdte-bce-runtime-" + os.environ["GITHUB_RUN_ID"]
OWNER = os.environ["GITHUB_RUN_ID"]
PORT = 18088
GRAPH = Path("fixtures/concept-graph.synthetic.json").read_bytes()
GRAPH_SHA = hashlib.sha256(GRAPH).hexdigest()
PASSWORD = "fixture-password-not-for-deployment"
IMAGE = bce.IMAGE_ID
MEASUREMENTS = []
MEMORY_CAP = 256 * 1024 * 1024


def command(*args, check=True):
    return subprocess.run(["docker", *args], check=check, capture_output=True, text=True, timeout=120)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def inspect():
    rows = json.loads(command("inspect", NAME).stdout)
    require(len(rows) == 1, "container identity ambiguous")
    row = rows[0]
    require(row["Config"]["Labels"].get("org.sempersupra.rdte.run") == OWNER,
            "foreign container")
    return row


def get(path, audience):
    require(path in ("/healthz", "/api/v1/concepts", "/api/v1/capabilities"),
            "unexpected fixture endpoint")
    require(audience in ("anonymous", "wrong_fixture", "fixture"), "unexpected audience")
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    headers = {}
    if audience != "anonymous":
        auth = "fixture-user:" + (PASSWORD if audience == "fixture" else "wrong-fixture-password")
        headers["Authorization"] = "Basic " + base64.b64encode(auth.encode()).decode()
    try:
        conn.request("GET", path, headers=headers)
        response = conn.getresponse()
        raw = response.read(2*1024*1024 + 1)
        require(len(raw) <= 2*1024*1024, "oversized fixture response")
        return response.status, json.loads(raw) if response.status == 200 else {}
    finally:
        conn.close()


def ready():
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if get("/healthz", "anonymous")[0] == 200:
                return
        except (OSError, ValueError, http.client.HTTPException):
            pass
        time.sleep(0.5)
    raise RuntimeError("fixture failed readiness")


def create(generation):
    command("run", "-d", "--name", NAME, "--label", "org.sempersupra.rdte.run=" + OWNER,
        "--user", "65532:65532", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "--pids-limit", "64", "--memory", "256m",
        "--publish", f"127.0.0.1:{PORT}:3086",
        "--mount", f"type=bind,source={ROOT}/password,target={bce.AUTH_FILE},readonly",
        "--mount", f"type=bind,source={ROOT}/graph.json,target={bce.GRAPH_FILE},readonly",
        "-e", "BCE_LISTEN=0.0.0.0:3086", "-e", "BCE_AUTH_USER=fixture-user",
        "-e", "BCE_AUTH_PASSWORD_FILE=" + bce.AUTH_FILE,
        "-e", "BCE_CPE_GRAPH_FILE=" + bce.GRAPH_FILE,
        "-e", "BCE_CPE_GRAPH_SHA256=" + GRAPH_SHA,
        "-e", "RDTE_GENERATION=" + str(generation), IMAGE)
    ready()


def stat_identity():
    out = []
    for name in ("password", "graph.json"):
        row = json.loads(subprocess.run(
            ["sudo", "python3", "-c",
             "import os,json,sys; s=os.lstat(sys.argv[1]); print(json.dumps([s.st_dev,s.st_ino,s.st_uid,s.st_mode,s.st_size]))",
             str(ROOT / name)], check=True, capture_output=True, text=True, timeout=10).stdout)
        require(row[2] == 65532 and row[3] == 0o100400, "fixture file permissions drift")
        out.append(row)
    digest = subprocess.run(["sudo", "sha256sum", str(ROOT / "graph.json")],
                            check=True, capture_output=True, text=True, timeout=10).stdout.split()[0]
    require(digest == GRAPH_SHA, "actual graph bytes drift")
    return out


def measure_owned_container(row, generation):
    """Observe actual cgroup v2 lifetime peak and bounded live samples.
    Runner-only: do not infer guest headroom or relax configured limits.
    """
    pid = row["State"]["Pid"]
    cid = row["Id"]
    require(type(pid) is int and pid > 0 and len(cid) == 64 and
            all(ch in "0123456789abcdef" for ch in cid), "invalid owned process identity")
    # Bind the cgroup path to the exact inspected disposable container.
    groups = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    paths = [line[3:] for line in groups if line.startswith("0::")]
    require(len(paths) == 1 and paths[0].startswith("/") and
            ".." not in Path(paths[0]).parts and cid in paths[0], "unbound cgroup v2 path")
    base = Path("/sys/fs/cgroup").resolve(strict=True)
    cg = (base / paths[0].lstrip("/")).resolve(strict=True)
    require(cg.is_relative_to(base) and cid in cg.as_posix(), "foreign cgroup")
    def metric(name):
        require(name in ("memory.current", "memory.peak", "memory.max"), "metric not admitted")
        raw = (cg / name).read_text().strip()
        require(raw.isascii() and raw.isdecimal(), "missing finite memory metric")
        return int(raw)
    started = time.monotonic()
    limit = metric("memory.max")
    require(limit == MEMORY_CAP, "effective memory cap drift")
    values = []
    for _ in range(6):
        current = metric("memory.current")
        peak = metric("memory.peak")
        require(0 < current <= peak <= limit, "invalid container memory observation")
        values.append((current, peak))
        time.sleep(0.2)
    same = inspect()
    require(same["Id"] == cid and same["State"]["Pid"] == pid and
            same["State"]["Running"] is True, "container changed during measurement")
    require(Path(f"/proc/{pid}/cgroup").read_text().splitlines() == groups,
            "cgroup changed during measurement")
    return {"generation": generation, "sample_count": len(values),
            "effective_memory_limit_bytes": limit,
            "maximum_sample_current_bytes": max(v[0] for v in values),
            "maximum_observed_lifetime_peak_bytes": max(v[1] for v in values),
            "elapsed_seconds": round(time.monotonic() - started, 6)}


def runtime(generation, baseline):
    row = inspect()
    require(row["Image"] == IMAGE and row["State"]["Running"] is True, "image/state drift")
    require(row["Config"]["User"] == "65532:65532", "runtime user drift")
    host = row["HostConfig"]
    require(host["ReadonlyRootfs"] is True and "ALL" in host["CapDrop"] and
            "no-new-privileges:true" in host["SecurityOpt"], "runtime restrictions drift")
    require(host["Memory"] == 256*1024*1024 and host["PidsLimit"] == 64, "runtime budget drift")
    require(host["PortBindings"] == {"3086/tcp":[{"HostIp":"127.0.0.1","HostPort":str(PORT)}]},
            "runtime ingress drift")
    mounts = row["Mounts"]
    require(len(mounts) == 2, "unexpected realized mount")
    expected = {bce.AUTH_FILE: str(ROOT/"password"), bce.GRAPH_FILE: str(ROOT/"graph.json")}
    for dest, source in expected.items():
        matches = [m for m in mounts if m["Destination"] == dest]
        require(len(matches) == 1 and matches[0]["Type"] == "bind" and
                matches[0]["Source"] == source and matches[0]["RW"] is False,
                "realized read-only mount drift")
    env = dict(item.split("=", 1) for item in row["Config"]["Env"])
    require("BCE_AUTH_PASSWORD" not in env and env.get("BCE_AUTH_PASSWORD_FILE") == bce.AUTH_FILE and
            env.get("BCE_CPE_GRAPH_SHA256") == GRAPH_SHA and env.get("RDTE_GENERATION") == str(generation),
            "runtime config drift")
    for key in ("BCE_SEARXNG_URL", "BCE_BITMAGNET_GRAPHQL", "BCE_SOVEREIGN_BASE_URL"):
        require(not env.get(key), "unexpected external integration")
    require(stat_identity() == baseline, "retained file identity drift")
    observed = observer.collect_api(get, GRAPH)
    require(observed["graph_sha256"] == GRAPH_SHA, "functional graph mismatch")
    MEASUREMENTS.append(measure_owned_container(row, generation))
    return row["Id"]


def remove_owned():
    row = inspect()
    command("rm", "-f", NAME)
    require(command("inspect", NAME, check=False).returncode != 0, "container residue")
    return row["Id"]


def main():
    require(command("inspect", NAME, check=False).returncode != 0, "preexisting name")
    baseline = stat_identity()
    phases = []
    experiment_started = time.monotonic()
    create(1)
    first = runtime(1, baseline)
    phases.append("created")
    command("stop", NAME)
    require(inspect()["State"]["Running"] is False and stat_identity() == baseline, "stop mismatch")
    phases.append("stopped")
    command("start", NAME)
    ready()
    require(runtime(1, baseline) == first, "container changed on start")
    phases.append("started")
    remove_owned()
    create(2)
    require(runtime(2, baseline) != first, "generation update did not recreate")
    phases.append("updated")
    remove_owned()
    create(1)
    runtime(1, baseline)
    phases.append("rolled_back")
    remove_owned()
    require(stat_identity() == baseline, "file retention on delete failed")
    phases.append("deleted")
    create(1)
    runtime(1, baseline)
    phases.append("reinstalled")
    remove_owned()
    require(stat_identity() == baseline, "retention before cleanup failed")
    require(len(MEASUREMENTS) == 5, "incomplete running-phase measurement")
    for row, phase in zip(MEASUREMENTS, ("created", "started", "updated", "rolled_back", "reinstalled")):
        row["phase"] = phase
    receipt = {"classification":"RUNNER_RUNTIME_PHASES_VERIFIED",
               "source_sha":bce.SOURCE, "image_config_id":IMAGE, "archive_sha256":bce.ARCHIVE_SHA,
               "observer_source":"2761daa78f945929c90bc0822d4acb0712f5efd6",
               "phases":phases, "actual_readonly_mounts":True, "retained_graph_sha256":GRAPH_SHA,
               "external_integrations_configured":False, "container_absent":True,
               "native_F2_F6":"NOT_RUN","release_admitted":False,
               "resource_classification":"HOSTED_DOCKER_MEASURED_NOT_ADMITTED",
               "measurement_scope":"container_cgroup_v2_only",
               "native_guest_headroom_observed":False,
               "native_resource_admission_inferred":False,
               "runtime_elapsed_seconds":round(time.monotonic()-experiment_started,6),
               "running_phase_measurements":MEASUREMENTS}
    Path(os.environ["BCE_RECEIPT"]).write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    print("BCE_FROZEN_RUNTIME_PHASES_VERIFIED", ",".join(phases))
    print("BCE_HOSTED_RESOURCE_MEASURED_NOT_ADMITTED", json.dumps({
        "running_phase_measurements":MEASUREMENTS,
        "runtime_elapsed_seconds":receipt["runtime_elapsed_seconds"]}, sort_keys=True))


if __name__ == "__main__":
    main()
