# Bitmagnet Concept Explorer

A read-only Go application for exploring metadata indexed by Bitmagnet. It provides a web UI, HTTP API, and CLI for bounded keyword and concept exploration. It does not download payloads or write tags or metadata to Bitmagnet.

## Security and network behavior

- Network-facing routes require Basic Auth. Set `BCE_AUTH_USER` with exactly one credential source: `BCE_AUTH_PASSWORD` or `BCE_AUTH_PASSWORD_FILE`. File mode accepts an existing readable regular file (16–1024 bytes after one optional LF/CRLF), read once at startup. The password bytes and host path are not logged. Restart after rotation. File mount is the preferred TrueNAS configuration; never commit secrets.
- Basic Auth does not encrypt traffic. Keep the app private or use independently qualified TLS termination. The source candidate defaults to container-only exposure; explicit host-port publishing must be configured and verified separately. Rendering a chart is not evidence that real TrueNAS ingress or protected research egress is qualified.
- The optional Bitmagnet GraphQL endpoint must use a literal private or loopback IP address or localhost. The app performs read-only queries.
- SearXNG is an explicit opt-in; selected query terms may be forwarded by its configured engines to third parties.
- The app runs as UID/GID 65532 with a read-only root filesystem in the TrueNAS package.

## Concept graph data

The graph loader accepts a **provisional display/query-expansion snapshot**, not policy rules or an accepted CPE decision model. It reads JSON with schema `bce-graph-preview-v1` from `BCE_CPE_GRAPH_FILE` and requires `BCE_CPE_GRAPH_SHA256` to match the file's SHA-256 (64 hexadecimal characters, without the `sha256:` prefix). The file is limited to 2 MiB. The API reports `pinned-preview-not-normative`; it never assesses or promotes concepts. The bundled graph fixtures are synthetic tests only.

For a standalone container, place an approved projection in a read-only mount, compute its digest, then set both values together when starting the container:

```sh
sha256sum ./graph.json
# Set BCE_CPE_GRAPH_FILE=/data/graph.json and BCE_CPE_GRAPH_SHA256=<64-hex digest>
# Mount the directory read-only at /data and restart with both settings.
```

When updating the projection, replace the versioned file and update its digest together, then restart the app. A mismatch fails closed. The candidate TrueNAS wizard has optional, read-only source/digest mounts for this provisional projection, but native installation and accepted CPE publication remain separate gates. No graph is bundled as policy data. A usable CPE projection must first be published and accepted by the upstream Concept Policy Engine authority.

## Sweep time and admission

Sweep execution has a 55-second handler deadline, one active sweep per process, and a 75-second HTTP write allowance. The write allowance includes the HTTP server's 15-second request-body read window plus handler execution and response serialization. The browser and command-line client share an 80-second timeout. Each sweep is bounded to at most 12 Bitmagnet terms (fanout four, eight seconds per request) and three sequential SearXNG requests (eight seconds per request, existing two-second pacing, process-local quota). The configured handler deadline covers the conservative 52-second sum of those limits plus scheduling and serialization margin. A saturated server rejects a new sweep with HTTP 503 before backend work starts; clients do not retry automatically. Other Bitmagnet API traffic shares the local backend admission slots, so the deadline may yield an explicit partial or failed result under contention rather than guaranteeing full completion.

If the deadline expires after some source results arrive, the API returns a `partial` result with failures and the explicit deadline. If no source result arrives it returns `failed`. A disconnected or canceled caller receives no final response; cancellation propagates to in-flight source requests and is not retried. None of these outcomes establishes corpus absence.

## Build and test

The project uses the Go standard library. With Go 1.27.1, run:

```sh
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test ./...
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go vet ./...
```

Build the container from this directory with `Containerfile`. The builder image is pinned by digest.

## TrueNAS app package

The source package is under `ix-dev/community/bitmagnet-concept-explorer/`. It is a candidate for Foundry lifecycle qualification and official catalog review; it is not represented as accepted or listed in the official catalog.

The latest published GitHub release is [v0.0.2](https://github.com/mark-e-deyoung/bitmagnet-concept-explorer/releases/tag/v0.0.2) (November 1, 2026). See [CHANGELOG.md](CHANGELOG.md) for recorded release boundaries. Release publication does not establish physical TrueNAS installation, official catalog acceptance or normative CPE promotion.

## Concept sweep file lists and metadata

The HTTP sweep endpoints accept the same JSON as `bce -operation sweep-plan -input request.json` and `bce -operation sweep -input request.json`. Use `file_inspection` to look up the paginated Bitmagnet file list for up to eight of the returned torrents. Each inspected file reports its path, size, descriptor kind when recognized, and the indexes of matched sweep or metadata terms. Recognized sidecars include release notes such as `.nfo` and `.diz`, named documentation, checksums, manifests, track listings, and subtitles. BCE reads file-list metadata and leaves payload acquisition to a separate workflow.

```json
{
  "query": "public film archive",
  "languages": ["en", "de", "th"],
  "metadata_terms": [{"kind": "director", "term": "Example Name"}],
  "sort": "seeders_desc",
  "group_by": "concept",
  "filters": {"min_seeders": 1},
  "file_inspection": {"max_torrents": 4, "max_files_per_torrent": 40, "expected_extensions": ["mkv", "mp4"]},
  "concept_view": {"include": ["example.film"], "exclude": ["example.trailer"]}
}
```

The response carries the submitted query, the planned terms, completed per-term coverage and per-term failures. File inspection distinguishes empty, populated, capped, incomplete and unavailable lists. Optional expected extensions compare each sampled package with the requested format while keeping every package visible. Literal filename matches are reported separately from normalized matches. Completed search terms and attempted file inspections carry UTC capture windows. These describe local execution timing only.

In the workbench, select a node in the graph or concept list, then stage it for search expansion, sweep inclusion, or sweep exclusion. Enable narrower descendants to follow the preview's hierarchy edges. The editable ID fields show the staged selection. Staging does not run a query. Branches beyond the eight-concept budget can be narrowed before staging.

Replace example IDs with IDs from the loaded graph. `concept_ids` adds graph terms to retrieval. `concept_view` operates on observed matches among the returned results. Include keeps any selected concept match. Exclude removes an observed match and preserves an unmatched or unknown result unless inclusion was also required. `group_by: "concept"` groups by matched concepts in titles and inspected paths and uses an unknown group for unmatched evidence. A result can appear in more than one group. SearXNG hits use their returned title and have separate concept groups. File inspection runs after metadata sorting and filtering, so a file-based concept match outside the inspection budget can remain unknown.

Sort by `seeders_desc` to prioritize observed availability, or use `group_by: "availability"` to distinguish observed seeders, zero observed seeders, and unknown counts. `filters.min_seeders: 1` selects results with at least one recorded seeder among the bounded returned pages. Availability is an observation of the index and can change.

Authors, producers, actors, actresses, directors, musicians, artists, and aesthetics are local indexed-text constraints. They can also match inspected filenames. Search hits do not verify a credit or aesthetic. `filters.genres` takes exact Bitmagnet genre facet values from the native facet response. Name and aesthetic constraints are not automatically sent to SearXNG. These are user-selected retrieval views. Policy and enforcement are owned outside BCE and CPE.
