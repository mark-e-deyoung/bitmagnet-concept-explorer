# BCE R1: three-arm reverse-mapping resolver bake-off

**Status: source-only, synthetic and non-normative.** Owning product DLE: [bitmagnet-tools #18](https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18). Related source-normalization work: public BCE [cross-reference contract #102](https://github.com/mark-e-deyoung/bitmagnet-concept-explorer/pull/102); local actor's real LAN/VPN and CPE catalog work are separate. This folder does **not** query an external provider, torrent, DHT, Bitmagnet, internet search or model endpoint. No personal/source-identifying data, catalog API keys or source licenses are imported.

## Actual execution

From the repository root, Go 1.22+:

```sh
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test -count=1 ./research/bce-resolver-bakeoff
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test -race -count=1 ./research/bce-resolver-bakeoff
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go vet ./research/bce-resolver-bakeoff
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go run ./research/bce-resolver-bakeoff -fixture research/bce-resolver-bakeoff/fixture.json -gold research/bce-resolver-bakeoff/gold.json
```

The existing public source-only GitHub Actions workflow executes root `go test ./...`; its test discovers this **non-nested** package and enforces the pinned `report.json`. It is not enough to rely on a previous PR head or on a different nested Go module's tests. After pushing, record the exact public run conclusion; in-progress, cancelled or skipped jobs are not PASS.

Files: `fixture.json` contains identical observation inputs for all three arms and a **synthetic registry snapshot** whose claims have SHA-256 pins; `gold.json` contains a separately evaluated synthetic answer key that is never passed to the `resolve` function; `report.json` is deterministic and byte-checked by `TestPinnedReport`. The synthetic fixtures intentionally use fictitious titles and made-up identifiers to qualify behavior, not to make real catalog claims. No claim of independent real-world source corroboration or statistical generalization is warranted.

## Same-cohort experiment

| Arm | Information admitted | Candidate state | What it does *not* prove |
| --- | --- | --- | --- |
| A `native` | Bitmagnet-like primary typed identifier only | `candidate`; no catalog query | Validity of external ID or torrent-to-work association |
| B `crosswalk` | A plus typed alternate content attributes, resolved through source-stamped **synthetic registry** | `evidence_supported_candidate` under mock snapshot, `held` on contradictory fields, bundles or conflicts | Independent verification, publisher attribution or CPE acceptance |
| C `hybrid` | B plus exact normalized title/alternative title, year, language and file-shape candidate ranking | Heuristic-only `held` candidates; refuses to override a contradictory structured ID | A reliable identity link inferred from filename similarity |

The candidate registry is represented in-process and incurs **zero HTTP requests**. Its sources, licenses and snapshot revision are synthetic; the bake-off does not measure latency of real websites, accuracy of live TMDb/Wikidata/Open Library providers, actual source independence, or any local corpus hit-rate. Those require a separately admitted and executed source-bound test.

Metrics count matching **truth relationships** from `gold.json`, not number of torrent rows. `candidate_recall = correct returned work links / total held-out work links`; `precision_among_returned = correct returned work links / (correct + incorrect returned work links)`. A native ID is scored using the *gold evaluator's* registry map only after native resolution; no registry facts enter the native arm. Heuristic candidates are deliberately scored even when held: those are retrieval hints, **not verified mappings**. Therefore 96.9% candidate recall is not 96.9% production resolution success. No `AutomaticPromotions` occur in any arm.

## Measured synthetic results (frozen output)

| Metric | Native | Exact crosswalk | Hybrid |
| --- | ---: | ---: | ---: |
| Cohort rows / gold work relations | 35 / 32 | 35 / 32 | 35 / 32 |
| Correct candidate relations | 9 | 16 | 31 |
| Incorrect returned candidates | 1 | 2 | 6 |
| Candidate recall | 28.125% | 50.0% | 96.875% |
| Precision among returned candidates | 90.0% | 88.889% | 83.784% |
| Abstained rows | 25 | 19 | 3 |
| Rows with review holds | 0 | 3 | 19 |
| Exact evidence-supported **synthetic** candidates | 0 | 13 | 13 |
| Automated CPE promotions / provider calls | 0 / 0 | 0 / 0 | 0 / 0 |

Recompute numeric results from the retained machine-readable report; do not use this table if either frozen input or report digest changes. The cohort is **deliberately constructed** so exact/alias/heuristic arms have coverage differences; these percentages are diagnostic demonstrations, not representative estimates or a bake-off winner.

## Negative controls and first failures

1. A source-stamped external ID may be **valid but attached to the wrong torrent**. An initial implementation allowed metadata disagreement to fall back to title matching; the new failing regression was reproduced before the correction. Now explicit kind/year conflict stays `metadata_disagreement_hold`, and the heuristic cannot override it.
2. A no-ID DHT-only observation remains unresolved; nonexistent publisher pages are never inferred from seeders or source keys.
3. Identical names at different years are disambiguated conservatively; two ISBN editions from the same title/year remain held when edition evidence is missing.
4. `tmdb:movie:202` and `tmdb:tv:202` remain different namespaces; bundle records can have several candidate works but remain held pending independent verification.
5. The registry claim digest binds the title, alternate titles, year, language, file shape, catalog identifiers and claimed source scope. Tampered claims and trailing JSON are refused; the report's `FixtureSHA256` and `GoldSHA256` independently pin both input files.
6. Fictitious provider families, fabricated ISBN/DOI/MBID fields and model-generated terms are never labeled real source evidence or CPE concepts.
7. A preliminary test failed because `report.json` had not yet been created; generated it, then passed. This is setup history, not an upstream provider failure.

## Next source-qualified experiment — separate admission

The local actor may run a **read-only aggregate field census** of the existing deployed Bitmagnet GraphQL schema, without exporting private identifiers. A separate remote public-data canary should use reviewed **nonpersonal/public identifiers only** (for example a documented public DOI and public ISBN/MBID) and capture source-native responses plus terms, timestamp, digest, redirect/status and unavailable-lookup evidence. Make no unapproved network calls on this research-only PR. Score a new held-out set whose truth comes from separately reviewed publisher/registry evidence, not the acquisition arm. Compare false merges, unresolvable identifiers, genuine independent-source confirmation, attribution/license fitness, per-domain/language coverage and actual API usage. Do not count a 404, CAPTCHA or refusal as semantic absence.

Integration path after independent qualification: CSA owns acquisitions/journal receipts; CPE owns typed identity, lexical/synonym and credit review; BCE shows read-only evidence for humans, HTTP/CLI automation and agents. Do not create a second concept engine or send raw CPE/private indexed artifacts to public GitHub Actions.
