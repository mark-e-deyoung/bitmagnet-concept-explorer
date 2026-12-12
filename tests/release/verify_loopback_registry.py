"""Read the exact frozen BCE image back from a disposable runner registry.
No registry discovery, arbitrary remote endpoint, upload or application execution.
"""
import gzip
import hashlib
import http.client
import io
import json
import re
import sys
from pathlib import Path

HOST = "127.0.0.1"
PORT = 15431
REPO = "bce-guest-fixture"
TAG = "cd43ba980721"
SOURCE = "cd43ba980721829578eda29e414f7a96618d21e4"
IMAGE_ID = "sha256:2733250041752c4998994c232f0663962ae4d87b9a39febfdf166f63954f75d4"
ARCHIVE = "a4ba3cb249ef7a700b3e8d52ce0c3f9db09d5b0df9ef284c1f52c8d20612326d"
LIMIT = 128 * 1024 * 1024
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
MANIFEST_TYPES = {
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
}
CONFIG_TYPES = {
    "application/vnd.docker.container.image.v1+json",
    "application/vnd.oci.image.config.v1+json",
}
GZIP_TYPES = {
    "application/vnd.docker.image.rootfs.diff.tar.gzip",
    "application/vnd.oci.image.layer.v1.tar+gzip",
}
RAW_TYPES = {"application/vnd.oci.image.layer.v1.tar"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def strict_object(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate JSON member")
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError("nonfinite JSON value")

    doc = json.loads(raw, object_pairs_hook=pairs, parse_constant=reject_constant)
    require(isinstance(doc, dict), "JSON object required")
    return doc


def read(path, accept=None):
    connection = http.client.HTTPConnection(HOST, PORT, timeout=20)
    try:
        connection.request("GET", path, headers={"Accept": accept} if accept else {})
        response = connection.getresponse()
        require(response.status == 200, "registry GET status mismatch")
        headers = {}
        for key, value in response.getheaders():
            key = key.lower()
            if key in ("docker-content-digest", "content-type", "content-length"):
                require(key not in headers, "ambiguous registry response header")
            headers[key] = value
        if "content-length" in headers:
            length = headers["content-length"]
            require(length.isascii() and length.isdecimal() and int(length) <= LIMIT,
                    "invalid registry content length")
        data = response.read(LIMIT + 1)
        if "content-length" in headers:
            require(len(data) == int(headers["content-length"]), "registry content length mismatch")
        require(len(data) <= LIMIT, "oversized registry object")
        return data, headers
    finally:
        connection.close()


def descriptor(desc, accepted):
    require(isinstance(desc, dict) and desc.get("mediaType") in accepted,
            "unsupported descriptor media type")
    require("urls" not in desc or desc["urls"] == [], "external descriptor URLs forbidden")
    digest = desc.get("digest")
    size = desc.get("size")
    require(isinstance(digest, str) and DIGEST.fullmatch(digest) and
            type(size) is int and 0 < size <= LIMIT, "malformed descriptor")
    data, _ = read("/v2/" + REPO + "/blobs/" + digest)
    require(len(data) == size and sha(data) == digest, "blob size/digest mismatch")
    return data


def verify(pushed_digest):
    require(isinstance(pushed_digest, str) and DIGEST.fullmatch(pushed_digest),
            "invalid push digest")
    accept = ", ".join(sorted(MANIFEST_TYPES))
    path = "/v2/" + REPO + "/manifests/"
    manifest_bytes, headers = read(path + TAG, accept)
    require(sha(manifest_bytes) == pushed_digest == headers.get("docker-content-digest"),
            "tag manifest identity drift")
    by_digest, headers_digest = read(path + pushed_digest, accept)
    require(by_digest == manifest_bytes and
            headers_digest.get("docker-content-digest") == pushed_digest,
            "digest fetch mismatch")
    manifest = strict_object(manifest_bytes)
    media_type = manifest.get("mediaType")
    require(type(manifest.get("schemaVersion")) is int and manifest["schemaVersion"] == 2 and
            media_type in MANIFEST_TYPES, "not a single image manifest")
    require(all(isinstance(h.get("content-type"), str) and
                h["content-type"].split(";", 1)[0].strip() == media_type
                for h in (headers, headers_digest)), "manifest content type mismatch")
    config_data = descriptor(manifest["config"], CONFIG_TYPES)
    require(sha(config_data) == IMAGE_ID, "archive configuration identity drift")
    config = strict_object(config_data)
    require(config.get("architecture") == "amd64" and config.get("os") == "linux",
            "platform drift")
    require(config["config"]["Labels"]["org.opencontainers.image.revision"] == SOURCE,
            "source label drift")
    require(config["config"]["User"] == "65532:65532" and
            config["config"]["Entrypoint"] == ["/bce"], "runtime metadata drift")
    diff_ids = config["rootfs"]["diff_ids"]
    layers = manifest["layers"]
    require(isinstance(diff_ids, list) and isinstance(layers, list) and
            0 < len(layers) == len(diff_ids) <= 16, "layer count mismatch")
    for layer, diff_id in zip(layers, diff_ids):
        raw = descriptor(layer, GZIP_TYPES | RAW_TYPES)
        if layer["mediaType"] in GZIP_TYPES:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(LIMIT + 1)
        require(len(raw) <= LIMIT and sha(raw) == diff_id, "uncompressed layer drift")
    return {"classification": "RUNNER_REGISTRY_BYTES_VERIFIED",
            "scope": "public_disposable_runner_loopback_only",
            "source_sha": SOURCE, "archive_sha256": ARCHIVE,
            "manifest_digest": pushed_digest, "manifest_config_id": IMAGE_ID,
            "verified_layer_count": len(layers), "native_guest_image_pull": "NOT_RUN",
            "native_F2_F6": "NOT_RUN", "release_admitted": False}


if __name__ == "__main__":
    result = verify(sys.argv[1])
    Path(sys.argv[2]).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("BCE_REGISTRY_MANIFEST_CONFIG_LAYERS_VERIFIED", result["manifest_digest"],
          result["verified_layer_count"])
