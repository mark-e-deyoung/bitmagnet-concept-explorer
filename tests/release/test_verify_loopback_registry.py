"""Public synthetic malformed-response controls; never use external endpoints."""
import gzip
import json
import unittest
from unittest.mock import patch, Mock

import verify_loopback_registry as registry


def encoded(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def fixture():
    raw = b"synthetic-layer"
    packed = gzip.compress(raw, mtime=0)
    config = encoded({"architecture": "amd64", "os": "linux",
        "config": {"Labels": {"org.opencontainers.image.revision": registry.SOURCE},
                   "User": "65532:65532", "Entrypoint": ["/bce"]},
        "rootfs": {"diff_ids": [registry.sha(raw)]}})
    media = "application/vnd.docker.distribution.manifest.v2+json"
    manifest = {"schemaVersion": 2, "mediaType": media,
                "config": {"mediaType": "application/vnd.docker.container.image.v1+json",
                    "digest": registry.sha(config), "size": len(config)},
                "layers": [{"mediaType": "application/vnd.docker.image.rootfs.diff.tar.gzip",
                    "digest": registry.sha(packed), "size": len(packed)}]}
    return manifest, config, packed


def witness(manifest_bytes, config, layer, *, change=None):
    digest = registry.sha(manifest_bytes)
    root = "/v2/" + registry.REPO
    headers = {"docker-content-digest": digest,
               "content-type": "application/vnd.docker.distribution.manifest.v2+json"}
    objects = {root + "/manifests/" + registry.TAG: (manifest_bytes, dict(headers)),
               root + "/manifests/" + digest: (manifest_bytes, dict(headers)),
               root + "/blobs/" + registry.sha(config): (config, {}),
               root + "/blobs/" + registry.sha(layer): (layer, {})}
    if change:
        change(objects, root, digest)
    with patch.object(registry, "IMAGE_ID", registry.sha(config)), patch.object(
            registry, "read", side_effect=lambda path, accept=None: objects[path]):
        return registry.verify(digest)


class RegistryTests(unittest.TestCase):
    def test_exact_fixture_verified_but_not_admitted(self):
        manifest, config, layer = fixture()
        result = witness(encoded(manifest), config, layer)
        self.assertEqual(result["verified_layer_count"], 1)
        self.assertFalse(result["release_admitted"])
        self.assertEqual(result["native_F2_F6"], "NOT_RUN")

    def test_manifest_headers_and_bytes_must_agree(self):
        manifest, config, layer = fixture()
        for change in (
            lambda o, r, d: o[r + "/manifests/" + registry.TAG][1].update(
                {"docker-content-digest": "sha256:" + "0" * 64}),
            lambda o, r, d: o[r + "/manifests/" + d][1].update({"content-type": "text/plain"}),
            lambda o, r, d: o.update({r + "/manifests/" + d: (b"{}", {"docker-content-digest": d})}),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                witness(encoded(manifest), config, layer, change=change)

    def test_duplicate_fields_and_noninteger_schema_rejected(self):
        manifest, config, layer = fixture()
        duplicate = b'{"schemaVersion":2,' + encoded(manifest)[1:]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            witness(duplicate, config, layer)
        manifest["schemaVersion"] = 2.0
        with self.assertRaisesRegex(ValueError, "single image"):
            witness(encoded(manifest), config, layer)

    def test_descriptor_bounds_and_external_urls(self):
        for key, value in (("size", True), ("size", -1), ("size", registry.LIMIT+1),
                           ("digest", "not-a-digest"), ("mediaType", "text/plain"),
                           ("urls", ["https://example.invalid/synthetic"])):
            manifest, config, layer = fixture()
            manifest["layers"][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                witness(encoded(manifest), config, layer)

    def test_blob_corruption_and_decoded_layer_drift(self):
        manifest, config, layer = fixture()
        def bad_blob(objects, root, digest):
            objects[root + "/blobs/" + registry.sha(layer)] = (b"X" * len(layer), {})
        with self.assertRaisesRegex(ValueError, "blob size/digest"):
            witness(encoded(manifest), config, layer, change=bad_blob)
        wrong = gzip.compress(b"different", mtime=0)
        manifest["layers"][0].update(digest=registry.sha(wrong), size=len(wrong))
        with self.assertRaisesRegex(ValueError, "uncompressed layer drift"):
            witness(encoded(manifest), config, wrong)

    def test_immutable_config_identity(self):
        manifest, config, layer = fixture()
        original = registry.sha(config)
        with patch.object(registry, "read", side_effect=lambda path, accept=None:
            (config, {}) if "/blobs/" in path else (
                encoded(manifest), {"docker-content-digest": registry.sha(encoded(manifest)),
                                    "content-type": manifest["mediaType"]})):
            self.assertNotEqual(original, registry.IMAGE_ID)
            with self.assertRaisesRegex(ValueError, "configuration identity drift"):
                registry.verify(registry.sha(encoded(manifest)))

    def test_read_refuses_redirect_and_bad_headers(self):
        for status, headers, body in (
            (302, [], b""), (500, [], b""),
            (200, [("Content-Type","x"), ("content-type","y")], b"a"),
            (200, [("Content-Length", "-1")], b"a"),
            (200, [("Content-Length", "2")], b"a"),
            (200, [("Content-Length", str(registry.LIMIT+1))], b""),
        ):
            response = Mock(status=status)
            response.getheaders.return_value = headers
            response.read.return_value = body
            connection = Mock()
            connection.getresponse.return_value = response
            with self.subTest(status=status, headers=headers), patch.object(
                    registry.http.client, "HTTPConnection", return_value=connection), self.assertRaises(ValueError):
                registry.read("/v2/test")
            connection.close.assert_called_once()

    def test_read_accepts_single_bounded_response(self):
        response = Mock(status=200)
        response.getheaders.return_value = [("Content-Length","3")]
        response.read.return_value = b"abc"
        connection = Mock()
        connection.getresponse.return_value = response
        with patch.object(registry.http.client, "HTTPConnection", return_value=connection) as ctor:
            self.assertEqual(registry.read("/v2/test")[0], b"abc")
            ctor.assert_called_once_with("127.0.0.1", 15431, timeout=20)
        connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
