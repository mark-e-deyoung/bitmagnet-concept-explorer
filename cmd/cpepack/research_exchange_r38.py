#!/usr/bin/env python3
"""Offline synthetic RO-Crate 1.1 + CSL-JSON -> CPE research representation.

Narrow R38 interop adapter; this is NOT a general RO-Crate/CSL validator.
Never contacts a provider, claims provenance, accepts CPE semantics, or
reads private corpora. Caller supplies an independently retained report hash.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

MAX_JSON = 1024 * 1024
PARTS = {"report.md", "references.json", "checksums.json"}
SHA = re.compile(r"[0-9a-f]{64}\Z")
IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,159}\Z")
CITE = re.compile(r"\[cite:([A-Za-z0-9_.:-]+)\]")


def reject(message: str) -> None:
    raise ValueError(message)


def object_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            reject("duplicate_json_key")
        result[key] = value
    return result


def read_limited(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        reject("missing_or_symlink_payload")
    if path.stat().st_size > MAX_JSON:
        reject("oversized_payload")
    return path.read_bytes()


def require_unicode_scalars(value):
    if isinstance(value, str):
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            reject("invalid_unicode_scalar")
    elif isinstance(value, dict):
        for key, item in value.items():
            require_unicode_scalars(key)
            require_unicode_scalars(item)
    elif isinstance(value, list):
        for item in value:
            require_unicode_scalars(item)


def parse_json(raw: bytes):
    def nonfinite(_value):
        reject("nonfinite_json_number")
    parsed = json.loads(
        raw.decode("utf-8", errors="strict"),
        object_pairs_hook=object_no_duplicates,
        parse_constant=nonfinite,
    )
    require_unicode_scalars(parsed)
    return parsed


def one_entity(index: dict, key: str):
    item = index.get(key)
    if not isinstance(item, dict):
        reject("missing_crate_entity")
    return item


def ref_id(value):
    if not isinstance(value, dict) or set(value) != {"@id"} or not isinstance(value["@id"], str):
        reject("invalid_crate_reference")
    return value["@id"]


def includes_type(entity, name):
    kinds = entity.get("@type", [])
    return kinds == name or isinstance(kinds, list) and name in kinds


def convert(crate: Path, expected_report_sha256: str, *, concept_id: str,
            reference_id: str, source_revision: str, visibility: str, rights: str):
    if not crate.is_dir() or crate.is_symlink():
        reject("invalid_crate_directory")
    for value in (concept_id, reference_id, source_revision):
        if not IDENT.fullmatch(value):
            reject("invalid_cpe_identifier")
    if not SHA.fullmatch(expected_report_sha256):
        reject("invalid_external_report_pin")
    observed = {p.name for p in crate.iterdir()}
    if observed != PARTS | {"ro-crate-metadata.json"}:
        reject("unexpected_or_missing_payload")
    if any((crate / name).is_symlink() for name in observed):
        reject("symlink_payload")
    metadata = parse_json(read_limited(crate / "ro-crate-metadata.json"))
    if not isinstance(metadata, dict) or metadata.get("@context") != "https://w3id.org/ro/crate/1.1/context":
        reject("unsupported_crate_context")
    graph = metadata.get("@graph")
    if not isinstance(graph, list) or not all(isinstance(item, dict) for item in graph):
        reject("invalid_crate_graph")
    index = {}
    for item in graph:
        entity_id = item.get("@id")
        if not isinstance(entity_id, str) or entity_id in index:
            reject("duplicate_or_invalid_crate_entity")
        index[entity_id] = item
    descriptor = one_entity(index, "ro-crate-metadata.json")
    root = one_entity(index, "./")
    if not includes_type(descriptor, "CreativeWork") or ref_id(descriptor.get("about")) != "./":
        reject("invalid_crate_descriptor")
    if ref_id(descriptor.get("conformsTo")) != "https://w3id.org/ro/crate/1.1":
        reject("unsupported_crate_version")
    if not includes_type(root, "Dataset") or not isinstance(root.get("hasPart"), list):
        reject("invalid_crate_dataset")
    ids = [ref_id(item) for item in root["hasPart"]]
    if len(ids) != len(set(ids)) or set(ids) != PARTS:
        reject("missing_or_unexpected_crate_part")
    for name in PARTS:
        if not includes_type(one_entity(index, name), "File"):
            reject("invalid_crate_file_type")
    report = read_limited(crate / "report.md")
    references_raw = read_limited(crate / "references.json")
    report_text = report.decode("utf-8", errors="strict")
    digest = hashlib.sha256(report).hexdigest()
    if digest != expected_report_sha256:
        reject("external_report_pin_mismatch")
    checksums = parse_json(read_limited(crate / "checksums.json"))
    if not isinstance(checksums, dict) or set(checksums) != {"report.md", "references.json"}:
        reject("incomplete_checksum_manifest")
    for name, raw in (("report.md", report), ("references.json", references_raw)):
        if checksums[name] != "sha256:" + hashlib.sha256(raw).hexdigest():
            reject("payload_hash_mismatch")
    references = parse_json(references_raw)
    if not isinstance(references, list) or not references:
        reject("invalid_csl_records")
    citation_ids = set()
    for ref in references:
        if not isinstance(ref, dict) or not all(isinstance(ref.get(key), str) and ref[key] for key in ("id", "title", "type")):
            reject("incomplete_csl_record")
        if ref["id"] in citation_ids:
            reject("duplicate_citation_identity")
        citation_ids.add(ref["id"])
    if not set(CITE.findall(report_text)).issubset(citation_ids):
        reject("unresolved_report_citation")
    # Bibliography is retained, unchanged, in the crate; not silently mapped to CPE semantics.
    return [{
        "schema_version": "cpe-representation-ref-research-v0",
        "reference_id": reference_id,
        "concept_id": concept_id,
        "role": "evidences",
        "modality": "text",
        "media_type": "text/markdown",
        "format_version": "markdown.v1",
        "artifact": {"kind": "raw-sha256", "digest": "sha256:" + digest},
        "visibility": visibility,
        "rights": rights,
        "source_revision": source_revision,
    }]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crate", type=Path, required=True)
    parser.add_argument("--expected-report-sha256", required=True)
    parser.add_argument("--concept-id", required=True)
    parser.add_argument("--reference-id", required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--visibility", choices=("public", "private"), required=True)
    parser.add_argument("--rights", choices=("redistributable", "restricted", "unknown"), required=True)
    args = parser.parse_args(argv)
    try:
        refs = convert(args.crate, args.expected_report_sha256,
                       concept_id=args.concept_id, reference_id=args.reference_id,
                       source_revision=args.source_revision, visibility=args.visibility,
                       rights=args.rights)
    except (OSError, UnicodeError, ValueError, TypeError) as exc:
        print("research_exchange_r38 REJECT: " + str(exc), file=sys.stderr)
        return 1
    print(json.dumps(refs, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
