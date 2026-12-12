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
    receipt = {"classification":"RUNNER_RUNTIME_PHASES_VERIFIED",
               "source_sha":bce.SOURCE, "image_config_id":IMAGE, "archive_sha256":bce.ARCHIVE_SHA,
               "observer_source":"2761daa78f945929c90bc0822d4acb0712f5efd6",
               "phases":phases, "actual_readonly_mounts":True, "retained_graph_sha256":GRAPH_SHA,
               "external_integrations_configured":False, "container_absent":True,
               "native_F2_F6":"NOT_RUN","release_admitted":False}
    Path(os.environ["BCE_RECEIPT"]).write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    print("BCE_FROZEN_RUNTIME_PHASES_VERIFIED", ",".join(phases))


if __name__ == "__main__":
    main()
