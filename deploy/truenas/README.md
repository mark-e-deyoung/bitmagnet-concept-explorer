# TrueNAS Deployment Wrapper (`bitmagnet-concept-explorer`)

This directory captures the TrueNAS custom-app deployment contract (stateless
`explorer` + mTLS `caddy` reverse proxy) so it can be recreated cleanly via
TrueNAS App Foundry / `midclt` without losing resource limits or TLS wiring.

## Contents
- `compose.truenas.yaml` — sanitized compose wrapper with explicit resource
  limits (`explorer`: `1.0` CPU / `512m`, `caddy`: `0.5` CPU / `256m`).
- `Caddyfile` — mTLS proxy contract listening on `:3443` and forwarding to
  `explorer:3086` with `Host: 127.0.0.1:3086`.
- `lower-check.py` — zero-dependency preflight lowering hook verifying required
  mTLS assets and env vars (returns JSON receipt; exit `0` ready, `2` blocked).

## Prerequisites on TrueNAS Host
1. Directory `${BCE_TLS_DIR:-/mnt/Apps/sf-bitmagnet-concept-explorer/tls}` containing:
   - `Caddyfile` (copied from this directory)
   - `server.crt`
   - `server.key` (mode `0600`)
   - `ca.crt` (client CA for `require_and_verify` mTLS)
2. Environment variables (never committed):
   - `BCE_AUTH_PASSWORD` (required, min 16 chars)
   - `BCE_AUTH_USER` (optional, default `explorer`)
   - `BCE_BITMAGNET_GRAPHQL` (optional, private/loopback `/graphql` URL)
   - `BCE_IMAGE` (optional, default `ghcr.io/mark-e-deyoung/bitmagnet-concept-explorer:0.0.1`)
   - `BCE_HTTPS_PORT` (optional, default `3443`)

## Lowering / Preflight Check
```bash
BCE_AUTH_PASSWORD=... python3 deploy/truenas/lower-check.py --tls-dir /mnt/Apps/sf-bitmagnet-concept-explorer/tls
```

The `ix-dev/community/bitmagnet-concept-explorer` chart remains single-purpose
(`explorer` only, `read_only: true`, UID `65532`, default `1` CPU / `512 MiB`)
so it stays reusable behind any reverse proxy. When deploying standalone on
TrueNAS, lower using `compose.truenas.yaml` after `lower-check.py` returns `0`.
