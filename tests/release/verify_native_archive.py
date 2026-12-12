#!/usr/bin/env python3
"""Read-only integrity check of the frozen public BCE Docker-save artifact.

No extraction of arbitrary paths, registry operations, live target, or image
execution. A Docker config digest is not a registry manifest digest.
"""
import argparse
import hashlib
import json
import pathlib
import tarfile

SOURCE = "cd43ba980721829578eda29e414f7a96618d21e4"
IMAGE_ID = "sha256:2733250041752c4998994c232f0663962ae4d87b9a39febfdf166f63954f75d4"
ARCHIVE = "a4ba3cb249ef7a700b3e8d52ce0c3f9db09d5b0df9ef284c1f52c8d20612326d"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect_archive(path, archive_digest, image_id, source):
    require(path.is_file() and 0 < path.stat().st_size <= 128*1024*1024, "archive size")
    require(digest_file(path) == archive_digest, "archive digest mismatch")
    with tarfile.open(path, "r:*") as archive:
        members = archive.getmembers()
        require(len(members) <= 512, "archive inventory too large")
        def member(name):
            require(isinstance(name, str) and name and not name.startswith("/"), "invalid member")
            require(".." not in pathlib.PurePosixPath(name).parts, "member outside archive")
            entries = [m for m in members if m.name == name]
            require(len(entries) == 1 and entries[0].isfile(), "missing or ambiguous regular member")
            require(entries[0].size <= 128*1024*1024, "oversized member")
            stream = archive.extractfile(entries[0])
            require(stream is not None, "unreadable member")
            return stream.read()
        manifest = json.loads(member("manifest.json"))
        require(isinstance(manifest, list) and len(manifest) == 1, "archive must contain one image")
        entry = manifest[0]
        config = member(entry["Config"])
        config_digest = "sha256:" + hashlib.sha256(config).hexdigest()
        require(config_digest == image_id, "archive image config digest mismatch")
        doc = json.loads(config)
        require(doc.get("os") == "linux" and doc.get("architecture") == "amd64", "wrong platform")
        labels = doc["config"]["Labels"]
        require(labels.get("org.opencontainers.image.revision") == source, "source label mismatch")
        require(labels.get("org.opencontainers.image.version") == "0.0.3-rc.1", "version label mismatch")
        require(doc["config"]["User"] == "65532:65532", "container user mismatch")
        require(doc["config"]["Entrypoint"] == ["/bce"], "entrypoint mismatch")
        layers = entry["Layers"]
        expected = doc["rootfs"]["diff_ids"]
        require(0 < len(layers) == len(expected) <= 32, "layer/diff-id count mismatch")
        for name, diff in zip(layers, expected):
            raw = member(name)
            # docker-save layers may be uncompressed or gzip compressed.
            if raw[:2] == b"\x1f\x8b":
                import gzip
                import io
                with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                    decoded = stream.read(128*1024*1024+1)
                require(len(decoded) <= 128*1024*1024, "decoded layer exceeds cap")
                raw = decoded
            require("sha256:" + hashlib.sha256(raw).hexdigest() == diff, "layer diff-id mismatch")
    return {"schema": "bce-frozen-archive-transport-evidence/v1",
            "classification": "ARCHIVE_CONTENT_VERIFIED",
            "source_sha": source, "archive_sha256": archive_digest,
            "image_config_id": config_digest, "verified_layer_count": len(layers),
            "registry_manifest_digest": None,
            "native_guest_image_pull": "NOT_RUN",
            "native_F2_F6": "NOT_RUN", "release_admitted": False}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=pathlib.Path)
    p.add_argument("--out", type=pathlib.Path, required=True)
    args = p.parse_args()
    result = inspect_archive(args.archive, ARCHIVE, IMAGE_ID, SOURCE)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("BCE_FROZEN_ARCHIVE_CONTENT_VERIFIED; registry manifest and native guest held")
