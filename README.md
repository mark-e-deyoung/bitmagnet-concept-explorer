# Bitmagnet Concept Explorer

A read-only Go application for exploring metadata indexed by Bitmagnet. It provides a web UI, HTTP API, and CLI for bounded keyword and concept exploration. It does not download payloads or write tags or metadata to Bitmagnet.

## Security and network behavior

- Network-facing routes require Basic Auth. Set `BCE_AUTH_USER` and `BCE_AUTH_PASSWORD` together; the password must contain at least 16 bytes.
- Basic Auth does not encrypt traffic. Keep the app unexposed or access it through a TLS-terminating reverse proxy. The TrueNAS chart defaults to inter-app exposure. Explicit host-port publishing is available, with a loopback host-IP default; remote Basic Auth access still requires a TLS-terminating reverse proxy.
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

When updating the projection, replace the versioned file and update its digest together, then restart the app. A mismatch fails closed. The TrueNAS chart supports optional paired read-only graph and evidence mounts with pinned digests. The standalone wrapper does not currently expose the equivalent projection wiring. No graph is bundled as policy data. A usable CPE projection must first be published and accepted by the upstream Concept Policy Engine authority.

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

The standalone custom-app wrapper in `deploy/truenas/` includes the stateless explorer and Caddy mTLS ingress. Its local prerequisite receipt checks staged assets only and never qualifies deployment. Use an immutable release image identity for qualification rather than the wrapper's mutable default tag.

The external profile in `profiles/apps/sf-bitmagnet-concept-explorer.json` is inventory metadata, not an independently executable or accepted native lowering plan. Port 3443 is the proxy ingress, not the explorer listener (3086). Native materialization must reconcile both services, immutable image identity, resource limits, ingress, privately provisioned TLS assets and retained-path ownership, and obtain an accepted target-specific plan. The profile intentionally lacks a Compose `file` field; adding one to invoke generic Compose would not demonstrate native TrueNAS application lifecycle qualification.

The latest published GitHub release is [v0.0.2](https://github.com/mark-e-deyoung/bitmagnet-concept-explorer/releases/tag/v0.0.2) (November 1, 2026). See [CHANGELOG.md](CHANGELOG.md) for recorded release boundaries. Release publication does not establish physical TrueNAS installation, official catalog acceptance or normative CPE promotion.
