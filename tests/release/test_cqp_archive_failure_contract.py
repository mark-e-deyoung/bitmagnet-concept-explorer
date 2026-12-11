#!/usr/bin/env python3
"""Public synthetic contract test for the existing CQP archive exporter.

Exercise the actual shell exporter with a process-local Docker test double.
No Docker daemon, registry, provider, credentials or retained site data.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
EXPORTER = ROOT / "research/cqp-oci/export-oci.sh"
FAKE_DOCKER = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
a = sys.argv[1:]
mode = os.environ["CQP_TEST_CASE"]
state = Path(os.environ["CQP_TEST_STATE"])
with (state / "calls.jsonl").open("a") as out:
    out.write(json.dumps(a) + "\n")
image_id = "sha256:" + "a" * 64
config = {
    "User": "65532:65532",
    "Entrypoint": ["/bce"],
    "Labels": {
        "org.opencontainers.image.revision": os.environ["CQP_TEST_SOURCE"],
        "org.opencontainers.image.version": os.environ["CQP_TEST_VERSION"],
    },
}
if a[:2] == ["image", "inspect"]:
    if "--format" not in a:
        if mode == "config-mismatch" and (state / "loaded").exists():
            config["User"] = "0:0"
        print(json.dumps([{"Id": image_id, "Config": config, "Os": "linux",
                           "Architecture": "amd64", "RepoDigests": []}]))
    else:
        fmt = a[a.index("--format") + 1]
        if ".Config.User" in fmt:
            print(config["User"])
        elif ".Config.Entrypoint" in fmt:
            print(json.dumps(config["Entrypoint"], separators=(",", ":")))
        elif "org.opencontainers.image.revision" in fmt:
            print(config["Labels"]["org.opencontainers.image.revision"])
        elif "org.opencontainers.image.version" in fmt:
            print(config["Labels"]["org.opencontainers.image.version"])
        elif ".Id" in fmt:
            print(image_id)
        else:
            raise SystemExit("unexpected image inspect format")
elif a[:2] == ["image", "load"]:
    if mode == "reload-failure":
        raise SystemExit(23)
    (state / "loaded").touch()
elif a[:2] == ["image", "rm"]:
    pass
elif a and a[0] == "save":
    Path(a[a.index("-o") + 1]).write_bytes(b"synthetic archive contract fixture\n")
elif a and a[0] == "build":
    assert a[a.index("--network") + 1] == "none"
    assert "--pull=false" in a
elif a and a[0] == "run":
    assert a[a.index("--network") + 1] == "none"
    assert "--read-only" in a and (state / "loaded").exists()
    print("synthetic-container")
elif a and a[0] == "inspect":
    fmt = a[a.index("--format") + 1]
    if ".State.Health.Status" in fmt:
        print("unhealthy" if mode == "unhealthy" else "healthy")
    elif ".Image" in fmt:
        print(image_id)
    else:
        raise SystemExit("unexpected runtime inspect format")
elif a and a[0] in ("pull", "logs", "rm"):
    pass
else:
    raise SystemExit("unexpected Docker test-double command: " + repr(a))
'''


def exercise(case):
    with tempfile.TemporaryDirectory(prefix="cqp-contract-") as directory:
        temp = Path(directory)
        bin_dir = temp / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "docker"
        fake.write_text(FAKE_DOCKER)
        fake.chmod(0o755)
        output = temp / "cqp-candidate-oci"
        output.mkdir()
        tar = output / "bce-cqp-candidate-image.tar"
        checksum = output / "SHA256SUMS"
        manifest = output / "candidate-manifest.json"
        if case != "healthy":
            # A previous handoff must not survive a fresh failed attempt.
            manifest.write_text('{"stage":"stale-test-fixture"}\n')
        env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
                   RUNNER_TEMP=str(temp), CQP_TEST_CASE=case,
                   CQP_TEST_STATE=str(temp),
                   CQP_TEST_SOURCE=subprocess.check_output(
                       ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                   CQP_TEST_VERSION=(ROOT / "VERSION").read_text().strip(),
                   PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(["bash", str(EXPORTER)], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=60)
        calls = [json.loads(line) for line in (temp / "calls.jsonl").read_text().splitlines()]
        assert any(c[:2] == ["image", "load"] for c in calls), (case, proc.stdout, proc.stderr)
        assert ["rm", "-f", "cqp-candidate-healthcheck"] in calls, (case, calls)
        if case == "healthy":
            assert proc.returncode == 0, (case, proc.stdout, proc.stderr)
            assert all(p.is_file() for p in (tar, checksum, manifest))
            receipt = json.loads(manifest.read_text())
            digest = hashlib.sha256(tar.read_bytes()).hexdigest()
            assert digest == receipt["archive_sha256"] == checksum.read_text().split()[0]
            assert receipt["archive_reload_identity"] == "PASS"
            assert receipt["health"] == "healthy" and receipt["registry_digest"] is None
            assert receipt["release_admitted"] is False
        else:
            assert proc.returncode != 0, (case, proc.stdout, proc.stderr)
            assert "CQP OCI candidate qualification FAILED" in proc.stderr, (case, proc.stderr)
            assert not any(p.exists() for p in (tar, checksum, manifest)), case
            assert "CQP_OCI_CANDIDATE_PASS=1" not in proc.stdout
            if case == "reload-failure":
                assert proc.returncode == 23
            if case == "config-mismatch":
                assert "archive reload identity mismatch" in proc.stderr
            if case == "unhealthy":
                assert "Candidate no-network Docker healthcheck failed" in proc.stderr
        print(json.dumps({"case": case, "result": "PASS", "exit_code": proc.returncode,
                          "archive_present": tar.exists(), "manifest_present": manifest.exists(),
                          "execution": "SYNTHETIC_DOCKER_TEST_DOUBLE"}), flush=True)


if __name__ == "__main__":
    for case in ("healthy", "reload-failure", "config-mismatch", "unhealthy"):
        exercise(case)
    print("CQP_ARCHIVE_FAILURE_CONTRACT_PASS=4/4; native positive OCI qualification remains separate")
