#!/usr/bin/env python3
"""Public authored synthetic and adversarial R38 research exchange tests."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import research_exchange_r38 as imp


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


class ResearchFixture:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.crate = Path(self.temp.name) / "crate"
        self.crate.mkdir()
        self.report = ("Original synthetic engine-study report. Deutsch, ภาษาไทย.\n"
                       "[cite:fictional-source-2026]\n").encode("utf-8")
        self.references = [{
            "id": "fictional-source-2026",
            "type": "article-journal",
            "title": "Synthetic multilingual article / ทดสอบ",
            "language": "de",
            "author": [{"family": "Beispiel", "given": "Ada"}],
            "issued": {"date-parts": [[2026]]},
        }]
        self.write("report.md", self.report)
        self.write("references.json", json_bytes(self.references))
        self.renew_manifest()
        self.metadata = {
            "@context": "https://w3id.org/ro/crate/1.1/context",
            "@graph": [
                {"@id": "ro-crate-metadata.json", "@type": "CreativeWork",
                 "about": {"@id": "./"},
                 "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"}},
                {"@id": "./", "@type": "Dataset", "name": "Original synthetic R38",
                 "hasPart": [{"@id": p} for p in sorted(imp.PARTS)]},
            ] + [{"@id": p, "@type": "File"} for p in sorted(imp.PARTS)],
        }
        self.write("ro-crate-metadata.json", json_bytes(self.metadata))
        self.external_pin = hashlib.sha256(self.report).hexdigest()

    def write(self, name, data):
        (self.crate / name).write_bytes(data)

    def renew_manifest(self):
        self.write("checksums.json", json_bytes({
            name: "sha256:" + hashlib.sha256((self.crate / name).read_bytes()).hexdigest()
            for name in ("report.md", "references.json")
        }))

    def make_args(self, **overrides):
        fields = {
            "crate": str(self.crate),
            "expected-report-sha256": self.external_pin,
            "concept-id": "public:literary-work",
            "reference-id": "research.synthetic.r38",
            "source-revision": "a" * 40,
            "visibility": "public",
            "rights": "redistributable",
        }
        fields.update({key.replace("_", "-"): value for key, value in overrides.items()})
        args = []
        for key, value in fields.items():
            args.extend(["--" + key, str(value)])
        return args

    def importer(self, **overrides):
        return subprocess.run(
            [sys.executable, "-B", str(HERE / "research_exchange_r38.py"), *self.make_args(**overrides)],
            cwd=ROOT, capture_output=True, text=True, timeout=15, check=False,
        )

    def assert_rejected(self, reason):
        result = self.importer()
        self.assertEqual(1, result.returncode, result.stdout)
        self.assertIn(reason, result.stderr)


class ResearchStructuralTests(ResearchFixture, unittest.TestCase):
    def test_valid_references_and_unicode_preserved(self):
        original_report = (self.crate / "report.md").read_bytes()
        original_bib = (self.crate / "references.json").read_bytes()
        result = self.importer()
        self.assertEqual(0, result.returncode, result.stderr)
        refs = json.loads(result.stdout)
        self.assertEqual("sha256:" + self.external_pin, refs[0]["artifact"]["digest"])
        self.assertEqual("public", refs[0]["visibility"])
        self.assertEqual(original_report, (self.crate / "report.md").read_bytes())
        self.assertEqual(original_bib, (self.crate / "references.json").read_bytes())
        self.assertEqual("ทดสอบ", json.loads(original_bib)[0]["title"].split(" / ")[1])

    def test_modified_report_rejected(self):
        self.write("report.md", self.report + b"changed")
        self.assert_rejected("external_report_pin_mismatch")

    def test_modified_report_and_recomputed_manifest_still_rejected(self):
        self.write("report.md", self.report + b"changed")
        self.renew_manifest()
        self.assert_rejected("external_report_pin_mismatch")

    def test_changed_bibliography_rejected(self):
        self.write("references.json", json_bytes([]))
        self.assert_rejected("payload_hash_mismatch")

    def test_missing_citation_rejected(self):
        self.references[0]["id"] = "different-source"
        self.write("references.json", json_bytes(self.references))
        self.renew_manifest()
        self.assert_rejected("unresolved_report_citation")

    def test_duplicate_csl_records_rejected(self):
        self.write("references.json", json_bytes(self.references * 2))
        self.renew_manifest()
        self.assert_rejected("duplicate_citation_identity")

    def test_duplicate_json_key_rejected(self):
        self.write("references.json", b'[{"id":"a","id":"b","type":"book","title":"t"}]')
        self.renew_manifest()
        self.assert_rejected("duplicate_json_key")

    def test_escaped_unpaired_surrogate_rejected(self):
        self.write("references.json", b'[{"id":"fictional-source-2026","type":"book","title":"\\ud800"}]')
        self.renew_manifest()
        self.assert_rejected("invalid_unicode_scalar")

    def test_crate_part_traversal_rejected(self):
        self.metadata["@graph"][1]["hasPart"].append({"@id": "../escape"})
        self.write("ro-crate-metadata.json", json_bytes(self.metadata))
        self.assert_rejected("missing_or_unexpected_crate_part")

    def test_missing_crate_payload_rejected(self):
        (self.crate / "references.json").unlink()
        self.assert_rejected("unexpected_or_missing_payload")

    def test_duplicate_crate_entity_rejected(self):
        self.metadata["@graph"].append({"@id": "report.md", "@type": "File"})
        self.write("ro-crate-metadata.json", json_bytes(self.metadata))
        self.assert_rejected("duplicate_or_invalid_crate_entity")

    def test_unsupported_crate_version_rejected(self):
        self.metadata["@graph"][0]["conformsTo"]["@id"] = "https://w3id.org/ro/crate/1.2"
        self.write("ro-crate-metadata.json", json_bytes(self.metadata))
        self.assert_rejected("unsupported_crate_version")

    def test_symlink_payload_rejected(self):
        target = self.crate / "report.md"
        link_target = Path(self.temp.name) / "report-original.md"
        target.rename(link_target)
        try:
            target.symlink_to(link_target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unsupported")
        self.assert_rejected("symlink_payload")


class ResearchCPEIntegrationTests(ResearchFixture, unittest.TestCase):
    def go_consumer(self, refs):
        selector = {
            "schema_version": "cpe-subset-research-v0",
            "profile_id": "research.r38",
            "root_concept_ids": ["public:literary-work"],
        }
        selector_path = Path(self.temp.name) / "selector.json"
        refs_path = Path(self.temp.name) / "representations.json"
        selector_path.write_bytes(json_bytes(selector))
        refs_path.write_bytes(json_bytes(refs))
        env = os.environ.copy()
        env.update({"GOTOOLCHAIN": "local", "GOPROXY": "off", "GOSUMDB": "off"})
        return subprocess.run(
            ["go", "run", "./cmd/cpepack",
             "-packages", "testdata/cpepack/packages.json",
             "-lock", "testdata/cpepack/lock.json",
             "-root", "test.public.literature",
             "-selector", str(selector_path),
             "-representations", str(refs_path)],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=120, check=False,
        )

    def test_native_go_cpepack_admits_research_only(self):
        import_result = self.importer()
        self.assertEqual(0, import_result.returncode, import_result.stderr)
        consumer = self.go_consumer(json.loads(import_result.stdout))
        self.assertEqual(0, consumer.returncode, consumer.stderr)
        result = json.loads(consumer.stdout)
        self.assertEqual("research_only", result["authority"])
        self.assertEqual(1, len(result["representations"]))
        self.assertEqual("sha256:" + self.external_pin,
                         result["representations"][0]["artifact"]["digest"])

    def test_native_go_rejects_private_public_projection(self):
        import_result = self.importer(visibility="private")
        self.assertEqual(0, import_result.returncode, import_result.stderr)
        consumer = self.go_consumer(json.loads(import_result.stdout))
        self.assertNotEqual(0, consumer.returncode)
        self.assertIn("private_representation_in_public_closure", consumer.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
