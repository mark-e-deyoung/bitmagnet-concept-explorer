# Foundry supplies the approved, digest-pinned Go builder image.
# Foundry must approve this exact builder identity before materialization.
ARG GO_BUILDER_IMAGE=golang:1.27.1-bookworm@sha256:8d48e12ec56735e9358640898b9d9b9fcca110612ed8a5567438c0a1baa24e66
FROM ${GO_BUILDER_IMAGE} AS build

WORKDIR /src
COPY . ./

# Release build identity is mandatory. Source and version are supplied by the
# invoking source-pinned pipeline; a missing/ambiguous value fails before tests.
ARG SOURCE_REVISION
ARG RELEASE_VERSION
RUN set -eu; \
    printf '%s\n' "$SOURCE_REVISION" | grep -Eq '^[0-9a-f]{40}$' \
      || { echo 'SOURCE_REVISION must be a lowercase 40-hex source commit' >&2; exit 2; }; \
    printf '%s\n' "$RELEASE_VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[A-Za-z0-9][A-Za-z0-9.-]*)?(\+[A-Za-z0-9][A-Za-z0-9.-]*)?$' \
      || { echo 'RELEASE_VERSION must be an explicit semantic version' >&2; exit 2; }

RUN GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test -count=1 ./... \
    && GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go vet ./...

ARG TARGETARCH
RUN CGO_ENABLED=0 GOOS=linux GOARCH=${TARGETARCH:-amd64} \
    GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly \
    go build -trimpath -ldflags="-s -w" -o /out/bce .

FROM scratch
COPY --from=build /out/bce /bce
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
ARG SOURCE_REVISION
ARG RELEASE_VERSION
LABEL org.opencontainers.image.title="Bitmagnet Concept Explorer" \
      org.opencontainers.image.version="${RELEASE_VERSION}" \
      org.opencontainers.image.revision="${SOURCE_REVISION}" \
      org.opencontainers.image.source="https://github.com/mark-e-deyoung/bitmagnet-concept-explorer"
USER 65532:65532
EXPOSE 3086
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 CMD ["/bce", "-healthcheck"]
ENTRYPOINT ["/bce"]
