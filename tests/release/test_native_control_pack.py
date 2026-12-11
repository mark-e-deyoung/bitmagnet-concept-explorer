"""Generated evidence controls; no real registry or native connection."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import build_native_control_pack as pack

GRAPH = Path("fixtures/concept-graph.synthetic.json").read_bytes()


def documents():
    a = {"source_sha": pack.SOURCE, "archive_sha256": pack.ARCHIVE,
         "native_F2_F6": "NOT_RUN", "release_admitted": False,
         "classification": "ARCHIVE_CONTENT_VERIFIED", "image_config_id": pack.IMAGE_ID,
         "verified_layer_count": 2, "registry_manifest_digest": None,
         "native_guest_image_pull": "NOT_RUN"}
    t = dict(a, classification="RUNNER_REGISTRY_ROUNDTRIP_VERIFIED",
             scope="public_disposable_runner_loopback_only",
             manifest_digest=pack.REGISTRY_MANIFEST, manifest_config_id=pack.IMAGE_ID,
             external_publication=False, runner_digest_pull_config_match=True,
             owned_registry_container_absent=True, candidate_image_absent=True,
             registry_http_endpoint_unreachable=True)
    r = dict(a, classification="RUNNER_RUNTIME_PHASES_VERIFIED",
             observer_source=pack.OBSERVER, phases=list(pack.PHASES),
             retained_graph_sha256=pack.sha(GRAPH), external_integrations_configured=False,
             actual_readonly_mounts=True, container_absent=True,
             owned_image_absent=True, owned_fixture_directory_absent=True)
    def row(obj):
        return obj, pack.sha(pack.json_bytes(obj))
    return ({"archive-receipt.json": row(copy.deepcopy(a)), "transport-receipt.json": row(t)},
            {"archive-receipt.json": row(copy.deepcopy(a)), "runtime-receipt.json": row(r)})


class PackTests(unittest.TestCase):
    def test_exact_pack_is_deterministic_and_held(self):
        control = pack.verify_documents(*documents(), GRAPH)
        self.assertEqual(control["admission"], "HELD")
        self.assertIsNone(control["native_registry_manifest"])
        self.assertFalse(control["provider_registered"])
        self.assertEqual(pack.pack_bytes(control, GRAPH), pack.pack_bytes(control, GRAPH))

    def test_runtime_phase_and_cleanup_drift(self):
        for key, value in (("phases", list(reversed(pack.PHASES))),
                           ("actual_readonly_mounts", False), ("owned_image_absent", 1),
                           ("observer_source", "a"*40), ("retained_graph_sha256", "0"*64),
                           ("native_F2_F6", "PASS"), ("release_admitted", True)):
            a,b = documents()
            b["runtime-receipt.json"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                pack.verify_documents(a,b,GRAPH)

    def test_registry_and_archive_identity_drift(self):
        for key, value in (("manifest_config_id", "sha256:"+"0"*64),
                           ("manifest_digest", "sha256:"+"1"*64),
                           ("native_guest_image_pull", "PASS"), ("external_publication", True)):
            a,b = documents()
            a["transport-receipt.json"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                pack.verify_documents(a,b,GRAPH)
        a,b = documents()
        b["archive-receipt.json"][0]["verified_layer_count"] = True
        with self.assertRaises(ValueError):
            pack.verify_documents(a,b,GRAPH)

    def test_graph_bytes_must_match_pinned_blob(self):
        with self.assertRaisesRegex(ValueError, "graph blob drift"):
            pack.verify_documents(*documents(), GRAPH+b" ")

    def test_zip_inventory_and_digest_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"receipt.zip"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("archive-receipt.json", "{}")
                z.writestr("transport-receipt.json", "{}")
            with self.assertRaisesRegex(ValueError, "ZIP digest drift"):
                pack.read_receipts(p, "registry")
            evidence = copy.deepcopy(pack.EVIDENCE)
            evidence["registry"]["zip_sha256"] = pack.sha(p.read_bytes())
            with patch.object(pack, "EVIDENCE", evidence):
                self.assertEqual(len(pack.read_receipts(p, "registry")), 2)
            with zipfile.ZipFile(p, "a") as z:
                z.writestr("unexpected.json", "{}")
            evidence["registry"]["zip_sha256"] = pack.sha(p.read_bytes())
            with patch.object(pack, "EVIDENCE", evidence), self.assertRaises(ValueError):
                pack.read_receipts(p, "registry")


if __name__ == "__main__":
    unittest.main()
