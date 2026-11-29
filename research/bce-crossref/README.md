# BCE source-to-identifier cross-reference contract — synthetic RDTE

**Scope:** public, offline, Go-stdlib research fixture. No live torrent, peer, DHT, tracker, catalog, website, RSS, SearXNG or Bitmagnet calls. This tool refuses any input not explicitly labeled `synthetic-no-source-claims`. It does not materialize canonical CPE identities or authorized production application output.

From this directory in the root BCE Go module (Go 1.22+; locally tested with Go 1.23.2):

```sh
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test -count=1 ./...
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test -race -count=1 ./...
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go vet ./...
go run . -input fixture.json
```

**Why:** The local actor observed a DHT-sourced hash with indexed seeder metadata but no public site listing, and a separate 10-row missing-ID cohort with only two held title/year matches. Neither negative lookup nor a title match establishes origin, catalog identity or a creator credit. A shared hash observed in multiple RSS feeds establishes multiple **observation relationships**, not multiple independent publishers. An infohash can refer to several packaged works, and one work can correspond to many torrents. Maintain distinct objects for torrent identity, feed listing, publisher claim, catalog work/edition/recording, person and dated observation.

### Explicit modeling rules

- BitTorrent v1 hex (40 characters) and Base32 (32 characters) normalize to a common `btih-v1` key; v2 uses the **full** `1220` multihash with 64 hex digest characters. Reject truncated v2 identifiers. Never infer an equivalence between v1 and v2 unless a separately verified hybrid metainfo observation binds both.
- `dht` and `tracker` evidence supports only `discovered_via`; it does **not** identify a website or uploader.
- `rss` and `torznab` require an actual feed locator, GUID and explicit exact hash in the item, producing `observed_in_...` edges. `site` requires a page locator with the exact infohash observed. `magnet_hint` is only an **unverified source claim**, not an origin.
- Catalog keys are fully typed and namespaced: `imdb:title:tt...`, `imdb:person:nm...`, `tmdb:movie`, `tmdb:tv`, `tmdb:person`, `isbn:edition`, `doi:work`, `doi:dataset`, and typed `musicbrainz:{artist,recording,release,release-group,work}`. Numeric `tmdb:movie:42` and `tmdb:tv:42` cannot merge. ISBN-10 is validated and canonicalized to ISBN-13; ISBN-13 is checksum validated. A DOI is not an ISBN; a MusicBrainz recording is not automatically a music release.
- Even a literal indexer-supplied ID is only a `candidate_catalog_identifier`: origin, source metadata, catalog state and independent review must establish a supported work mapping. IDs guessed from free text are held. Conflicting IDs for the same hash and typed namespace are held pending review. A torrent person/name mention does not establish actor, director, producer or other credit; link `person —role→ work` from a separate attributed catalog claim.
- Deduplicate exact repeat observation IDs and reject divergent payloads reusing one ID. Each edge carries the original observation ID, relation and status. Output uses SHA-256 of scrubbed scheme+host+path (no credentials, query or fragment) rather than emitting query API keys, private URL paths or access tokens. The full original source locator belongs solely in private custody; because different query parameters can collapse onto one scrubbed path, distinct feed entry GUIDs and source evidence identities must still be preserved.
- Output intentionally sets `accepted_identity_links` and `verified_original_publishers` to **zero**. This is a conservative evidence-grammar acceptance test, not an identity resolver or an allegation about material distribution rights.

### Follow-up qualification (different owners)

The **local actor** retains original private/hash/corpus evidence, current search/provider limits, approved source permissions, versioned licensed catalog snapshots and real work/credit joins in CPE #462. The **remote actor** can test the public converter against additional synthetic many-to-many, type-collision, multilingual false-friend and source-diversity fixtures on public free-tier CI. Source-specific adapters belong to CSA, catalog graph/acceptance to CPE, read-only display/query to BCE; do not duplicate those engines here. The source-facing schema needs review/adaptation before any real intake.

Specification references: [BEP9](https://www.bittorrent.org/beps/bep_0009.html), [BEP52](https://www.bittorrent.org/beps/bep_0052.html), [Torznab](https://torznab.github.io/spec-1.3-draft/external/newznab/api.html), [Bitmagnet importer](https://github.com/bitmagnet-io/bitmagnet/blob/main/internal/importer/importer.go), [TMDb ID finding](https://developer.themoviedb.org/docs/finding-data), [Open Library work/edition](https://openlibrary.org/dev/docs/api/books), [Crossref DOI API](https://www.crossref.org/documentation/retrieve-metadata/rest-api), [MusicBrainz typed MBIDs](https://musicbrainz.org/doc/MusicBrainz_Identifier). DLE: https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18.
