# TrueNAS Deployment Wrapper (`bitmagnet-concept-explorer`)

This directory captures the TrueNAS custom-app deployment contract (stateless
`explorer` + mTLS `caddy` reverse proxy) so it can be recreated cleanly via
TrueNAS App Foundry / `midclt` without losing resource limits or TLS wiring.

## Contents
- `compose.truenas.yaml` — sanitized compose wrapper with explicit resource
  limits (`explorer`: `1.0` CPU / `512m`, `caddy`: `0.5` CPU / `256m`).
- `Caddyfile` — mTLS proxy contract listening on `:3443` and forwarding to
  `explorer:3086` with `Host: 127.0.0.1:3086`.
- `lower-check.py` — local, read-only prerequisite check using Python 3 and
  the system OpenSSL CLI (returns a JSON receipt; exit `0` prerequisites met,
  `2` blocked). It is not a deployment-plan or native-runtime qualification.

## Prerequisites on TrueNAS Host
1. Directory `${BCE_TLS_DIR:-/mnt/Apps/sf-bitmagnet-concept-explorer/tls}` containing:
   - `Caddyfile` (copied from this directory)
   - `server.crt` (PEM server leaf followed by any intermediate certificates)
   - `server.key` (one unencrypted PEM private key, mode `0600`)
   - `ca.crt` (PEM client CA trust bundle for `require_and_verify` mTLS;
     this need not be the issuer of the server certificate)

   All four files must be nonempty, readable, regular files rather than symlinks,
   at most 1 MiB each. The check limits each certificate bundle to 16 certificates
   and verifies certificate parseability, time validity, CA role and OpenSSL
   server/client-CA purpose, plus server certificate/private-key correspondence.
2. Environment variables (never committed):
   - `BCE_AUTH_PASSWORD` (required, 16–1024 bytes with no CR or LF)
   - `BCE_AUTH_USER` (optional, default `explorer`; max 256 bytes with no colon,
     CR, or LF)
   - `BCE_BITMAGNET_GRAPHQL` (optional, private/loopback `/graphql` URL)
   - `BCE_IMAGE` (optional, default `ghcr.io/mark-e-deyoung/bitmagnet-concept-explorer:0.0.1`)
   - `BCE_HTTPS_PORT` (optional, default `3443`)

## Lowering / Preflight Check
Supply credentials through the approved private operator mechanism; do not enter
real secret values into command history. Then run:

```bash
python3 deploy/truenas/lower-check.py --tls-dir /mnt/Apps/sf-bitmagnet-concept-explorer/tls
```

The JSON receipt deliberately omits the local directory path, credential values,
certificate and key bytes, and OpenSSL diagnostic text. It retains fixed file and
environment-variable names, missing and invalid lists, fixed diagnostic codes,
and the planned (not independently observed) resource-limit values. Exit 0 sets
`ok: true` only for `scope: "prerequisites_only"`; it always reports
`deployment_qualified: false`. Missing OpenSSL, malformed or expired
certificates, mismatched keys, unreadable files, or invalid credentials block
the check.

This check cannot establish that the Caddyfile will parse, that a relying client
trusts the complete server chain or expected TLS hostname, that the runtime
has the required mounts/permissions, or that ingress, the actual mTLS handshake,
immutable image identity, retained-state ownership, rollback, and other Foundry
plan/target gates pass. Re-observe the staged assets before lowering; this
snapshot is not an immutable admission receipt.

The `ix-dev/community/bitmagnet-concept-explorer` chart remains single-purpose
(`explorer` only, `read_only: true`, UID `65532`, default `1` CPU / `512 MiB`)
so it stays reusable behind an approved reverse proxy. For standalone TrueNAS,
`compose.truenas.yaml` is the proposed wrapper; a successful prerequisite check
is necessary but not sufficient for an accepted Foundry lowering plan.

Run the public-synthetic prerequisite regression tests (no production assets):

```bash
python3 -IB -m unittest discover -s deploy/truenas -p test_lower_check.py -v
```
