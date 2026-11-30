# R4 actual BCE + official SearXNG integration RDTE

This public **synthetic-only** end-to-end integration builds the *actual* BCE Go application from the exact PR head using its digest-pinned `Containerfile`, boots it with its normal inherited Basic Auth and opt-in CQP Bitmagnet JSON endpoint, connects to a local mock Bitmagnet GraphQL service, and queries through an official pinned SearXNG `json_engine` using the `!bm` local engine. All three services share a disposable Docker **internal network** with **no published ports**. OCI image pulls and the BCE build occur before the test network is created; no SearXNG web provider, DHT or real Bitmagnet is contacted by the tests.

Use only a public free-tier standard Ubuntu GitHub runner or an expressly disposable local Linux Docker instance:

```sh
bash research/cqp-e2e/run-e2e.sh
```

The test establishes: authenticated BCE GET, source failure vs genuine no-result, typed UTF-8/fullwidth retention, no raw infohash in BCE/SearXNG JSON, actual `!bm` result mapping and explicit negative provider health behavior. It does **not** establish full CPE semantic planning, private CSA execution/admission, real Bitmagnet v0.10.1, local Foundry or VPN gates, or a human per-item deep link (the BCE façade exposes only a private workbench root link). All static passwords/secrets are synthetic throwaway test values; do not deploy these YAML files or expose the engine on a public SearXNG server.

CPE #202 owns concept semantics; CSA #141 owns admitted target lowering; BCE owns this narrow local-only read-only adapter. [BCE DLE #18](https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18) is the authoritative progress and acceptance register.
