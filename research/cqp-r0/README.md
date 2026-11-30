# Concept Query Planner R0 — synthetic contract reference

**Research-only, source-safe, no network and no execution authority.** This is a Go stdlib reference implementation for CPE/CSA owners to compare with their established concepts/AdapterExecutionPlan. It is not a new CPE authority, standalone search service, SearXNG plugin, or adopted shared production schema.

The root Go module compiles `research/cqp-r0` as a normal Go package:

```sh
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test -count=1 ./research/cqp-r0
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test -race -count=1 ./research/cqp-r0
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go vet ./research/cqp-r0
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go run ./research/cqp-r0 -input research/cqp-r0/fixture.json
```

Inputs are explicitly labeled synthetic, bounded, rejected on unknown or duplicate JSON keys, and digest-pinned against a **declared** research projection. The declarative fingerprint does not authenticate CPE or the source evidence. This prototype only supports `should`-relation *candidate retrieval*; `must`, `exclude`, target capability loss, high collision risk and missing external consent refuse the entire plan. No unreviewed query is actually sent. Term language/script, leading zero, Unicode width and concept ancestry are retained without silently converting them into equivalence or provider-supported filters. There are separate bounds of 12 local Bitmagnet and 3 external SearXNG requests. The output's `execution_authorized` and `cpe_promotion` stay false.

This contract is an exploratory compatibility proposal to [CPE #202](https://github.com/mark-e-deyoung/concept-policy-engine-private/issues/202) and [CSA #141](https://github.com/mark-e-deyoung/concept-search-adapters-private/issues/141), tracked in the authoritative [BCE DLE #18](https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18). They own semantic meaning and provider lowering/execution respectively. Public source-only CI can qualify this code without private source, indexed Bitmagnet titles, infohashes or provider credentials. A synthetic test result cannot open the previously closed 24/24 request campaign or qualify native TrueNAS.
