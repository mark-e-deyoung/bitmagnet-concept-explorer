"""Deterministic public synthetic product control for the frozen BCE image.

The pack binds original evidence and fixture bytes; it is not a native
provider, registry publication, admission, or a replacement for the retained
original image archive. No network or application execution.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import tarfile
import zipfile

from verify_native_archive import SOURCE, ARCHIVE, IMAGE_ID
from verify_loopback_registry import strict_object

GRAPH_BLOB = "26b8becc73351d9f320b97cac03d465747fe20a6"
SOURCE_ZIP = "9d2e7374aeff10792215f129b816015c6134453ae4ff98817feaa625d1c88b49"
REGISTRY_MANIFEST = "sha256:38d6b9068fe7683b9588f9bc89c97545caf63d02c747f370faf61342d2a2dda0"
OBSERVER = "2761daa78f945929c90bc0822d4acb0712f5efd6"
PHASES = ["created", "stopped", "started", "updated", "rolled_back", "deleted", "reinstalled"]
EVIDENCE = {
    "registry": {"run": 48760381513, "artifact": 16509552216,
                 "zip_sha256": "9fb45753c614d3136edf3030f842d20941cb0a23595b6a5d416a64825f5fc30b",
                 "member": "transport-receipt.json"},
    "runtime": {"run": 48762151822, "artifact": 16509363658,
                "zip_sha256": "6e90b5e068ee186185aee9ffd3afd3060f68be480f684146d8717e79ff3c14d3",
                "member": "runtime-receipt.json"},
}
LIMIT = 32768


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(doc):
    return (json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False,
                       allow_nan=False) + "\n").encode()


def graph_identity(graph):
    require(type(graph) is bytes and 0 < len(graph) <= 2*1024*1024, "graph bound")
    blob = hashlib.sha1(b"blob " + str(len(graph)).encode() + b"\0" + graph).hexdigest()
    require(blob == GRAPH_BLOB, "frozen graph blob drift")
    obj = strict_object(graph)
    require(obj.get("schema_version") == "bce-graph-preview-v1" and
            obj.get("snapshot_id") == "synthetic-ui-fixture-only-001",
            "graph is not the pinned public synthetic fixture")
    return sha(graph)


def read_receipts(path, kind):
    spec = EVIDENCE[kind]
    require(path.is_file() and 0 < path.stat().st_size <= 256*1024, "receipt ZIP bound")
    raw = path.read_bytes()
    require(sha(raw) == spec["zip_sha256"], "receipt ZIP digest drift")
    expected = {"archive-receipt.json", spec["member"]}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        rows = archive.infolist()
        require(len(rows) == 2, "unexpected ZIP inventory")
        result = {}
        for row in rows:
            p = PurePosixPath(row.filename)
            require(not row.is_dir() and not p.is_absolute() and ".." not in p.parts and
                    p.name in expected and p.name not in result and 0 < row.file_size <= LIMIT,
                    "ambiguous or oversized receipt member")
            value = archive.read(row)  # CRC checked by zipfile
            require(len(value) == row.file_size, "receipt member length drift")
            result[p.name] = (strict_object(value), sha(value))
        require(set(result) == expected, "missing receipt member")
    return result


def frozen_scope(doc):
    require(doc.get("source_sha") == SOURCE and doc.get("archive_sha256") == ARCHIVE and
            doc.get("native_F2_F6") == "NOT_RUN" and doc.get("release_admitted") is False,
            "source or native/release scope drift")


def verify_documents(registry, runtime, graph):
    graph_sha = graph_identity(graph)
    for bundle in (registry, runtime):
        archive = bundle["archive-receipt.json"][0]
        frozen_scope(archive)
        require(archive.get("classification") == "ARCHIVE_CONTENT_VERIFIED" and
                archive.get("image_config_id") == IMAGE_ID and
                type(archive.get("verified_layer_count")) is int and
                archive["verified_layer_count"] == 2 and
                archive.get("registry_manifest_digest") is None and
                archive.get("native_guest_image_pull") == "NOT_RUN",
                "archive receipt drift")
    t = registry["transport-receipt.json"][0]
    frozen_scope(t)
    require(t.get("classification") == "RUNNER_REGISTRY_ROUNDTRIP_VERIFIED" and
            t.get("scope") == "public_disposable_runner_loopback_only" and
            t.get("manifest_digest") == REGISTRY_MANIFEST and
            t.get("manifest_config_id") == IMAGE_ID and
            type(t.get("verified_layer_count")) is int and t["verified_layer_count"] == 2 and
            t.get("native_guest_image_pull") == "NOT_RUN" and
            t.get("external_publication") is False and
            all(t.get(k) is True for k in ("runner_digest_pull_config_match",
                "owned_registry_container_absent", "candidate_image_absent",
                "registry_http_endpoint_unreachable")), "registry receipt drift")
    r = runtime["runtime-receipt.json"][0]
    frozen_scope(r)
    require(r.get("classification") == "RUNNER_RUNTIME_PHASES_VERIFIED" and
            r.get("observer_source") == OBSERVER and r.get("image_config_id") == IMAGE_ID and
            r.get("phases") == PHASES and r.get("retained_graph_sha256") == graph_sha and
            r.get("external_integrations_configured") is False and
            all(r.get(k) is True for k in ("actual_readonly_mounts", "container_absent",
                 "owned_image_absent", "owned_fixture_directory_absent")),
            "runtime receipt drift")
    evidence = {}
    for kind, bundle in (("registry", registry), ("runtime", runtime)):
        evidence[kind] = dict(EVIDENCE[kind],
            member_sha256={name: row[1] for name, row in sorted(bundle.items())})
    return {
        "schema": "bce-frozen-product-control/v1",
        "classification": "PREPARED_ONLY",
        "scope": "public_synthetic_product_control_only",
        "source_sha": SOURCE,
        "archive": {"repository": "mark-e-deyoung/bitmagnet-concept-explorer",
                    "run": 48747679898, "artifact": 16501779123,
                    "zip_sha256": SOURCE_ZIP, "tar_sha256": ARCHIVE,
                    "image_config_id": IMAGE_ID, "verified_layer_count": 2},
        "graph": {"path": "fixtures/graph.json", "git_blob": GRAPH_BLOB,
                  "sha256": graph_sha, "bytes": len(graph)},
        "runner_evidence": evidence,
        "runner_registry_manifest": REGISTRY_MANIFEST,
        "runner_runtime_phases": PHASES,
        "native_target_requested": "25.04.2.6",
        "native_registry_manifest": None,
        "native_guest_image_pull": "NOT_RUN",
        "native_F2_F6": "NOT_RUN",
        "provider_registered": False,
        "admission": "HELD",
        "release_admitted": False,
    }


def pack_bytes(control, graph):
    entries = {"control.json": json_bytes(control), "fixtures/graph.json": graph}
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, raw in sorted(entries.items()):
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mode = 0o444
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            tar.addfile(info, io.BytesIO(raw))
    result = out.getvalue()
    with tarfile.open(fileobj=io.BytesIO(result), mode="r:") as tar:
        members = tar.getmembers()
        require([m.name for m in members] == sorted(entries), "control pack inventory drift")
        for m in members:
            require(m.isfile() and tar.extractfile(m).read() == entries[m.name],
                    "control pack member readback drift")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--graph", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    require(args.graph.is_file() and args.graph.stat().st_size <= 2*1024*1024, "graph size")
    graph = args.graph.read_bytes()
    control = verify_documents(read_receipts(args.registry, "registry"),
                               read_receipts(args.runtime, "runtime"), graph)
    pack = pack_bytes(control, graph)
    require(pack == pack_bytes(control, graph), "nondeterministic control pack")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out/"bce-frozen-product-control.tar").write_bytes(pack)
    (args.out/"control-receipt.json").write_bytes(json_bytes({
        "classification": "PREPARED_ONLY", "source_sha": SOURCE,
        "control_sha256": sha(json_bytes(control)), "pack_sha256": sha(pack),
        "pack_bytes": len(pack), "graph_sha256": control["graph"]["sha256"],
        "native_F2_F6": "NOT_RUN", "release_admitted": False}))
    print("BCE_PRODUCT_CONTROL_PREPARED_ONLY", sha(pack), len(pack))


if __name__ == "__main__":
    main()
