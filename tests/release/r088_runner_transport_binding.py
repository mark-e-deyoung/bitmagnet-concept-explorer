"""Actual runner registry/image observations with explicit native API fixture doubles.

The exact Foundry consumer is unchanged. No TrueNAS, native job, guest identity,
admission, application execution, external publication or production connection.
The only effect here is the fixed digest pull in this disposable public runner.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import verify_loopback_registry as registry


def require(ok, message):
    if not ok:
        raise ValueError(message)


def docker(*args):
    result = subprocess.run(["docker", *args], capture_output=True,
                            timeout=120, check=False)
    require(result.returncode == 0, "fixed runner Docker command failed")
    return result.stdout


def image_rows():
    ids = set(docker("image", "ls", "-aq", "--no-trunc").decode().splitlines())
    if registry.IMAGE_ID not in ids:
        return []
    rows = json.loads(docker("image", "inspect", registry.IMAGE_ID))
    require(type(rows) is list and len(rows) == 1, "runner image identity ambiguous")
    row = rows[0]
    require(row.get("Id") == registry.IMAGE_ID and type(row.get("RepoDigests")) is list,
            "runner image inventory mismatch")
    return [{"id": row["Id"], "repo_digests": row["RepoDigests"]}]


def registry_runtime(name, run):
    rows = json.loads(docker("container", "inspect", name))
    require(type(rows) is list and len(rows) == 1, "runner registry identity ambiguous")
    row = rows[0]
    cfg, host = row["Config"], row["HostConfig"]
    require(row["State"]["Running"] is True and
            cfg["Labels"]["org.sempersupra.rdte.run"] == run and
            host["ReadonlyRootfs"] is True and host["Memory"] == 268435456 and
            host["PidsLimit"] == 64 and "ALL" in host["CapDrop"] and
            "no-new-privileges:true" in host["SecurityOpt"] and
            host["RestartPolicy"]["Name"] == "unless-stopped" and
            host["PortBindings"]["5000/tcp"] == [{"HostIp":"127.0.0.1","HostPort":"15431"}] and
            "REGISTRY_STORAGE_FILESYSTEM_ROOTDIRECTORY=/tmp/registry" in cfg["Env"],
            "runner registry resource/forwarding contract drift")
    require(set(host["Tmpfs"]) == {"/tmp"} and
            {"rw", "noexec", "nosuid", "size=128m"} <= set(host["Tmpfs"]["/tmp"].split(",")),
            "runner registry tmpfs drift")
    require(cfg["Image"] == "registry@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373",
            "runner registry image pin drift")
    require(host.get("Binds") in (None, []) and
            not any(m.get("Type") == "bind" for m in row["Mounts"]),
            "unexpected runner registry bind mount")
    return row["Id"]


def run():
    require(len(sys.argv) == 4, "expected Foundry checkout, control ZIP and receipt")
    foundry, control_path, output = (Path(p).resolve(strict=i!=2)
                                     for i,p in enumerate(sys.argv[1:]))
    sys.path.insert(0, str(foundry / "tests/consumers/bce"))
    import bce_native_transport_binding as transport
    import bce_native_control_input as control
    from test_bce_native_transport_binding import Harness

    raw = control_path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == control.CONTROL_ZIP_SHA,
            "original control bytes differ")
    p = transport.plan(raw)
    require(p["source_sha"] == registry.SOURCE and
            p["archive_sha256"] == registry.ARCHIVE and
            p["manifest_digest"] == control.RUNNER_MANIFEST and
            p["native_apply_authorized"] is False and
            p["provider_registered"] is False, "transport plan identity/authority drift")
    run_id = os.environ["GITHUB_RUN_ID"]
    require(run_id.isascii() and run_id.isdecimal(), "invalid run identity")
    name = "rdte-bce-registry-" + run_id
    before_registry_id = registry_runtime(name, run_id)
    h = Harness(p)  # actual middleware, identity, config and job are NOT available
    image_samples = []
    verifier_receipts = []

    def call(method, params):
        response = h.call(method, params)  # fixture validates exact methods/params
        if method == "app.image.query":
            response = image_rows()
            image_samples.append(bool(response))
        return response

    def verify(digest):
        result = registry.verify(digest)  # exact existing live loopback verifier
        verifier_receipts.append(result)
        return result

    # These are explicit synthetic occurrence identities, not guest/boot proof.
    expected = {k: hashlib.sha256(("synthetic-runner:" + run_id + ":" + k).encode()).hexdigest()
                for k in transport.OCCURRENCE}
    expected.update(session_identity="synthetic-runner-" + run_id,
                    before_id="before-pull", after_id="after-pull")
    before = transport.observe_before(raw, expected, call=call, verify_registry=verify)
    require(before["image_inventory"] == "ABSENT" and
            before["native_execution_proven"] is False, "pre-pull readback drift")

    # The sole pull effect is this fixed public runner command; the native job
    # row passed to the observer is a deliberately synthetic Harness response.
    docker("pull", p["guest_ref"])
    after = transport.observe_after(raw, expected, before, 9,
                                    call=call, verify_registry=verify)
    require(after["classification"] == "TRANSPORT_OBSERVATIONS_CONSISTENT_NOT_ADMITTED" and
            after["image_inventory"] == "MATCHED" and
            after["image_config_id"] == registry.IMAGE_ID and
            after["manifest_digest"] == control.RUNNER_MANIFEST and
            after["native_guest_image_pull"] == after["native_F2_F6"] == "NOT_RUN" and
            after["native_apply_authorized"] is False and
            after["native_execution_proven"] is False and
            after["provider_registered"] is False and
            after["release_admitted"] is False, "post-pull scope/identity drift")
    require(image_samples == [False,False,True,True] and
            len(verifier_receipts) == 2 and verifier_receipts[0] == verifier_receipts[1],
            "actual before/after registry or image observations drift")
    require(registry_runtime(name, run_id) == before_registry_id, "runner registry replaced")
    require("app.image.pull" not in [method for method, _ in h.calls],
            "observer invoked effect callback")
    result = {
        "classification": "RUNNER_TRANSPORT_ADAPTER_INTEGRATION_MATCH",
        "source_sha": registry.SOURCE, "archive_sha256": registry.ARCHIVE,
        "control_sha256": control.CONTROL_SHA, "control_zip_sha256": control.CONTROL_ZIP_SHA,
        "manifest_digest": control.RUNNER_MANIFEST, "image_config_id": registry.IMAGE_ID,
        "runner_registry_runtime_contract_matched": True,
        "runner_registry_bytes_verified_count": len(verifier_receipts),
        "runner_registry_layer_count": verifier_receipts[0]["verified_layer_count"],
        "runner_image_inventory_presence": image_samples,
        "runner_digest_pull_config_match": True,
        "native_api_job_and_occurrence_fixture_only": True,
        "native_guest_image_pull": "NOT_RUN", "native_F2_F6": "NOT_RUN",
        "native_execution_proven": False, "native_apply_authorized": False,
        "provider_registered": False, "release_admitted": False,
        "external_publication": False, "cleanup": "PENDING_INDEPENDENT_READBACK",
    }
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("R088_RUNNER_TRANSPORT_ADAPTER_INTEGRATION_MATCH; native callbacks FIXTURE_ONLY")


if __name__ == "__main__":
    run()
