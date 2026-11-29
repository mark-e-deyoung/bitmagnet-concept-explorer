# BCE identifier lookup and Bitmagnet evidence field matrix (research; 2026-11-29)

**Authority:** [BCE DLE #18](https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18); [CPE work #462](https://github.com/mark-e-deyoung/concept-policy-engine-private/pull/462). This is a source review and provider bake-off specification, not a release, proof of live-provider availability or permission to send local corpus identifiers to a third party. It is deliberately separate from the synthetic-only qualifier in this folder. The local actor owns real LAN and VPN-backed tests. Do not send private titles, infohashes, local IPs, credentials, API keys or indexed metadata to public GitHub Actions.

## Upstream Bitmagnet source census

Source read at upstream `bitmagnet-io/bitmagnet` main on 2026-11-29, not yet qualified against the actual site's pinned v0.10.0 build or full target GraphQL authorization boundary:

| Source / GraphQL field | Existing primitive | Research use and false-positive boundary |
| --- | --- | --- |
| `graphql/schema/models.graphqls` / `Torrent.sources` | `key`, `name`, `importId`, `seeders`, `leechers` | Separately record each source-observed channel; import ID need not equal per-item permalink/feed GUID. `dht` is discovery, not site origin. |
| `torrents_torrent_sources.gen.go` | `source`, `import_id`, `published_at`, `created_at`, `updated_at` and source-specific counts | Timestamped evidence; do not equate earliest with original publication. |
| `torrents.go` / `Seeders()` | Maximum source count, **not sum** | Availability hint, not publication proof or independent corroboration. |
| `torrents.gen.go`, `torrents.go` | Torrent name, size, file status/count, `private` in DB, magnet URI, tags, timestamps | Validate hash identity and create artifact-level candidates. Privacy-safe API must not expose private/raw fields accidentally. |
| `TorrentFile` / `torrent_files.gen.go` | File path, extension, index, size | Derive bounded multiset/ordered file-tree signatures; same filename/size is only a *candidate*. |
| `torrent_pieces.gen.go` (DB only) | Piece length and piece SHA-1 data | Potential content identity comparison for aligned v1 pieces; not in GraphQL. Read-only privileged DB qualification needed; never fetch torrent payloads from this task. |
| `TorrentContent`, `torrent_contents.gen.go` | Typed `contentSource`, `contentId`, episodes, languages, release group, video modifiers | Primary typed ID first, then narrow episode/edition/release disambiguation. A release group is not necessarily publisher/producer. |
| `Content`, `content.gen.go` | Original title/language, release date/year, adult assertion, overview, collections | Source-bound descriptions and candidate multilingual labels. Catalog summaries are not independent confirmations of torrent→work mapping. |
| `Content.attributes` / `content.go` | `Content.Identifier(source)` checks primary ID and `attributes[key=id,source]`; `ExternalLinks()` handles IMDb/TMDb/TVDB | **Reuse existing crosswalk.** Persist typed `{contentType,source,id}`, not unqualified number. |
| `torrent_hints.gen.go` | Import-proposed title, year, catalog ID, technical attributes | Hint/claim, not independently verified catalog identity. |
| `torrent_tags.gen.go`, `content_collections.gen.go` | Tags; genres and other classifications | Provisional concept candidates with original source and ambiguity. |

**Version warning:** Upstream public GraphQL uses `Hash20` and model `protocol.ID` is 20 bytes. The standalone research qualifier supports v2 identities, but do **not** infer that the target Bitmagnet instance supports v2-only hashes. Reconcile exact deployed interface before using it. The `magnetUri` synthesized from an infohash is **not** a source website.

## Free or free-tier resolution sources (official docs and constraints)

| Exact/near-exact lookup | Website/API documentation | Access, custody and CPE value |
| --- | --- | --- |
| Public dataset **infohash** | [Academic Torrents API](https://academictorrents.com/docs/api.html) / `GET /apiv2/entry/INFOHASH`; [nightly XML database](https://academictorrents.com/docs/searching.html) | Free public research corpus; preserve originating item/permalink, declared dataset metadata and source timestamp. Coverage is specific to Academic Torrents, not the global DHT. Offline XML is preferable for repeated hashes. |
| Known Internet Archive **item identifier** | [Internet Archive search API](https://archive.org/advancedsearch.php) and `https://archive.org/metadata/ITEM_IDENTIFIER` | Search and retrieve item-level metadata. The Archive identifier is *not* a BTIH; no assumed universal reverse-lookup by infohash. Keep item contributor/source/license separate. |
| IMDb `tt...` / `nm...` and TMDb scoped IDs | [TMDb /find](https://developer.themoviedb.org/docs/finding-data), [TMDb FAQ](https://developer.themoviedb.org/docs/faq) | Free developer API **for noncommercial use with API key and required attribution**; `/find` crosswalks external IDs, then movie/TV/person and credits. Film/TV/person IDs are separate namespaces; credit role and source independently checked. |
| IMDb/TVDB show ID | [TVmaze free API](https://www.tvmaze.com/api) / `lookup/shows?imdb=tt...` or `thetvdb=...` | Free keyless TV series resolution and episodes; limited to its catalog; 301/404 outcomes must not be counted as equivalent publisher verification. |
| Cross-domain external IDs | [Wikidata identifiers](https://www.wikidata.org/wiki/Help:Identifiers), [data access](https://www.wikidata.org/wiki/Wikidata:Data_access), [license](https://www.wikidata.org/wiki/Wikidata:Licensing) | Free CC0 multilingual labels, Wikidata QIDs and crosswalks e.g. IMDb P345, ISBN P212/P957; statements need source/rank/qualifier capture and independent review. SPARQL for precise scoped queries, offline dumps for bulk. |
| ISBN-10/13, Open Library Work/Edition, OCLC/LCCN | [Open Library ISBN/Works/Edition APIs](https://openlibrary.org/dev/docs/api/books), [usage and rate limits](https://openlibrary.org/developers/api) | Free: 1 request/sec anonymous, 3/sec with identified user-agent; monthly dumps for bulk. ISBN→**edition**→work; translation/revision is not same edition. |
| ISBN, LCCN, OCLC to book-volume metadata | [Google Books Volumes API](https://developers.google.com/books/docs/v1/using) | Free public lookup subject to Google API/project key and quota/terms; source may show alternate edition. Not a work-level identity oracle. |
| Library control numbers, subjects | [Library of Congress SRU](https://www.loc.gov/apis/additional-apis/search-retrieval-via-url/) | Public bibliographic/authority metadata and subject headings; bibliographic control IDs are not rights assertions. |
| MusicBrainz MBIDs / ISRC / ISWC | [MusicBrainz WS2](https://musicbrainz.org/doc/MusicBrainz_API), [license](https://musicbrainz.org/doc/About/Data_License) | Free noncommercial live API, no key, meaningful user agent, **1 request/sec**. Model work/composition vs recording vs release vs release group vs artist vs label separately. Core CC0; tags/annotations supplementary BY-NC-SA. Data dumps support offline. |
| DOI | [Crossref REST](https://www.crossref.org/documentation/retrieve-metadata/rest-api/), [DataCite REST](https://support.datacite.org/docs/rest-api) | Free anonymous DOI lookup: deposited paper/dataset metadata, authors, related identifiers and subject terms. Abstracts can carry separate copyright. Crossref polite pool recommended. |
| DOI/PMID/PMCID | [NCBI PMC ID converter](https://pmc.ncbi.nlm.nih.gov/tools/xref-ids/) | Public typed identifier bridge; distinguishes publications, versions and repository access. |
| DOI / OpenAlex ID | [OpenAlex API](https://help.openalex.org/api/) / [2026 authentication](https://help.openalex.org/api/authentication/) / [topics](https://help.openalex.org/data/topics/) | Basic keyless use currently described; free API key grants more budget, **$1/day free**, rate-limited paid overflow. Model-assigned OpenAlex **topics** are hypotheses, not source-verified semantics; older *concepts* field is deprecated. Free quarterly bulk snapshot. |
| Game identity, developer and publisher (IGDB ID, external Steam AppID) | [IGDB API](https://api-docs.igdb.com/) | Free API with Twitch developer OAuth client; pricing and commercial-partner terms must be reconciled before product integration. Game, involved company and platform are different identities. Catalog/publisher names require sourced roles; Steam AppID is not a torrent infohash. |
| Public software repo and version/tag | [GitHub public Releases API](https://docs.github.com/en/rest/releases/releases) | Free unauthenticated lookup on public repositories, with API limits; source release tag/asset digests can identify an authorized software distribution. `repo + tag` is not a cryptographic assertion that a torrent contains that release. |
| Organizational ROR / ISNI | [ROR](https://ror.org/registry) | Free CC0 API and downloadable dump, organization identity and crosswalks. Not a human producer credit. |
| Personal authority VIAF and ORCID | [VIAF API](https://www.oclc.org/developer/api/oclc-apis/viaf.en.html), [ORCID public API](https://info.orcid.org/what-is-orcid/services/public-api/) | Free authority identities with licenses/credentials and limits; VIAF ODC-BY; ORCID public API noncommercial use and public records only. Never infer that same-name people or organizations authored/produced a work. |

**Avoid automatic acceptance based on a free lookup.** Exact IDs support identity inside a namespace; evidence that the torrent actually represents that identified work is a *different* assertion. Returning 404, denied, CAPTCHA, or no-results is coverage evidence, not a negative identity fact. An external listing with a magnet is observed-at, not original publisher. Never turn a request to a catalog into torrent acquisition or payload download.

## Reuse and qualification sequence

1. **Read-only census** of current Bitmagnet GraphQL and DLE: collect per-field presence/coverage on a bounded local cohort with private aggregate receipts, including how often IDs come from `Content.Identifier(source)` or import hints. Do not export actual sampled hashes/paths/titles.
2. **Offline source-backed adapter bakeoff**, using reviewed CC0 or clearly distributable fixtures: exact ID → primary catalog record vs Wikidata crosswalk vs lexical title/year candidate. Measure candidate coverage, false joins, conflicts, review burden, latency, license compatibility and source independence.
3. **Claim normalization and CPE admission:** typed identity, relation (observed_at/listed_at/same_work_as/edition_of/recording_of/credited_as/producer_of), source role, URL/custody hash, source freshness, license, language, exact field anchor, provenance and review state. Inferred topic/genre remains a *prediction* until reviewed.
4. **Bounded public engine validation** with synthetic known publisher identifiers, *never* real private Bitmagnet hashes. Real LAN/VPN exact-source identification and per-provider consent stay with the local actor and separate DLE authority.
5. **Three-audience output** over the same read-only projection and evidence: human provenance inspector, versioned API/CLI, and agent machine-readable plan + unreconciled gaps. The CPE owner controls actual semantic promotion; BCE must not fork CPE.

## Current hard negatives
- Known DHT discovery/seeders but no verified listing site in the locally tested exact-hash source cohort.
- A sampled missing-IMDb-ID cohort yielded **two held** title/year matches and **zero accepted** links. No publisher attribute.
- Multiple torrent hashes may refer to one work and one torrent bundle may contain multiple works. Similar file trees or matching release names cannot force 1:1 catalog links.
- License/terms vary: free-to-query does not mean free-to-republish. Keep Open Library, TMDb, IMDb, ORCID, MusicBrainz supplementary data and publisher descriptions separately licensed.
