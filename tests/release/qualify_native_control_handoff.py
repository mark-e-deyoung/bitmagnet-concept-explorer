#!/usr/bin/env python3
"""Exercise the existing producer and Foundry consumer on original public inputs.

Offline, no effect callbacks, native credentials, new provider, or image build.
The caller supplies the pinned public Foundry checkout and original ZIPs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import build_native_control_pack as producer


def require(ok, message):
    if not ok:
        raise ValueError(message)


def qualify(foundry, inputs):
    sys.path.insert(0, str(foundry.resolve() / "tests/consumers/bce"))
    import bce_native_consumer as bce
    import bce_native_control_input as consumer
    import bce_native_transport_binding as transport

    root = Path(__file__).resolve().parents[2]
    graph = (root / "fixtures/concept-graph.synthetic.json").read_bytes()
    registry = producer.read_receipts(inputs / "16509552216.zip", "registry")
    runtime = producer.read_receipts(inputs / "16509363658.zip", "runtime")
    control = producer.verify_documents(registry, runtime, graph)
    pack = producer.pack_bytes(control, graph)
    raw = (inputs / "16512020748.zip").read_bytes()
    # Do not replace the consumer's independently reviewed immutable constants.
    original, original_graph = consumer.read_control_zip(raw)
    require(original == control and original_graph == graph,
            "cross-owner control or graph differs")
    with zipfile.ZipFile(inputs / "16512020748.zip") as archive:
        require(archive.read("bce-frozen-product-control.tar") == pack,
                "producer did not recreate original deterministic tar")
    seed = consumer.prepare(raw)
    plan = transport.plan(raw)
    require(seed == consumer.prepare(raw) and plan == transport.plan(raw),
            "nondeterministic preparation")
    for result in (seed, plan):
        require(result["classification"] == "PREPARED_ONLY"
                and result["native_apply_authorized"] is False
                and result["provider_registered"] is False
                and result["native_F2_F6"] == "NOT_RUN"
                and result["release_admitted"] is False,
                "unexpected native authority")
        require(result["source_sha"] == bce.SOURCE
                and result["control_sha256"] == consumer.CONTROL_SHA
                and result["target_version"] == bce.TARGET,
                "preparation identity drift")
    require(plan["archive_sha256"] == bce.ARCHIVE_SHA
            and plan["pull_intent"] == {"method": "app.image.pull",
                                       "params": [{"image": plan["guest_ref"]}]}
            and plan["manifest_digest"] == producer.REGISTRY_MANIFEST
            and plan["resource_caps_not_measurement"]["native_guest_budget"] == "UNKNOWN"
            and plan["resource_caps_not_measurement"]["seed_and_product_overlap_permitted"] is False,
            "transport intent or budget drift")
    require(seed["seed_network"] == "none"
            and seed["seed_cleanup_before_product"] is True,
            "seed boundary drift")
    # Three altered inputs for each existing entrypoint. No effect callbacks.
    for bad in (raw + b"x", raw[:-1], raw[:100] + bytes([raw[100] ^ 1]) + raw[101:]):
        for fn in (consumer.read_control_zip, consumer.prepare, transport.plan):
            try:
                fn(bad)
            except bce.ContractError:
                continue
            raise ValueError("altered original accepted")
    # The planning output is not a native image witness; do not make a fake one.
    try:
        bce.guest_fixture(plan, consumer.GRAPH_SHA)
    except bce.ContractError:
        pass
    else:
        raise ValueError("prepared transport plan used as native image receipt")
    return {"classification": "ORIGINAL_CONTROL_HANDOFF_PREPARED_ONLY",
            "source_sha": bce.SOURCE,
            "control_zip_sha256": hashlib.sha256(raw).hexdigest(),
            "control_tar_sha256": hashlib.sha256(pack).hexdigest(),
            "graph_sha256": consumer.GRAPH_SHA,
            "seed_materialization_identity": seed["seed_materialization_identity"],
            "registry_config_identity": plan["registry_config_identity"],
            "manifest_digest_expected_not_observed_native": plan["manifest_digest"],
            "native_guest_budget": "UNKNOWN",
            "negative_controls": 10, "provider_registered": False,
            "native_F2_F6": "NOT_RUN", "release_admitted": False}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--foundry", required=True, type=Path)
    p.add_argument("--inputs", required=True, type=Path)
    args = p.parse_args()
    print(json.dumps(qualify(args.foundry, args.inputs), sort_keys=True))
