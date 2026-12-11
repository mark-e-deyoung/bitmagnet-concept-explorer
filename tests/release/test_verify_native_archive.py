import hashlib
import io
import json
import pathlib
import tarfile
import tempfile
import unittest
from verify_native_archive import inspect_archive, digest_file, SOURCE


class ArchiveTests(unittest.TestCase):
    def fixture(self, path, layer=b"fixture-layer", expected_layer=b"fixture-layer"):
        config=json.dumps({"os":"linux","architecture":"amd64",
            "config":{"Labels":{"org.opencontainers.image.revision":SOURCE,
                               "org.opencontainers.image.version":"0.0.3-rc.1"},
                      "User":"65532:65532","Entrypoint":["/bce"]},
            "rootfs":{"diff_ids":["sha256:"+hashlib.sha256(expected_layer).hexdigest()]}}).encode()
        manifest=json.dumps([{"Config":"config.json","Layers":["layer.tar"]}]).encode()
        with tarfile.open(path,"w") as archive:
            for name,data in (("manifest.json",manifest),("config.json",config),("layer.tar",layer)):
                info=tarfile.TarInfo(name)
                info.size=len(data)
                archive.addfile(info,io.BytesIO(data))
        return "sha256:"+hashlib.sha256(config).hexdigest()

    def test_exact_content(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/"fixture.tar"
            config=self.fixture(path)
            result=inspect_archive(path,digest_file(path),config,SOURCE)
            self.assertEqual(result["verified_layer_count"],1)
            self.assertIsNone(result["registry_manifest_digest"])
            self.assertFalse(result["release_admitted"])

    def test_rejects_archive_config_layer_and_source_drift(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/"fixture.tar"
            config=self.fixture(path)
            for archive_hash, config_hash, source in (
                ("0"*64,config,SOURCE),(digest_file(path),"sha256:"+"0"*64,SOURCE),
                (digest_file(path),config,"0"*40)):
                with self.assertRaises(ValueError):
                    inspect_archive(path,archive_hash,config_hash,source)
            config=self.fixture(path,layer=b"wrong")
            with self.assertRaisesRegex(ValueError,"diff-id"):
                inspect_archive(path,digest_file(path),config,SOURCE)


if __name__=="__main__":
    unittest.main()
