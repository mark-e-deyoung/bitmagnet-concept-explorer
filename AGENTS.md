# Agent entrypoint — Bitmagnet Concept Explorer

This is the **public, source-safe** development entrypoint. It is not an authority register, approval or runtime configuration. Read `README.md` for supported product behavior and the owning [private product DLE](https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18) for *current* scope, state, claims, code pins, evidence, open blockers and handoff. If the private DLE is inaccessible, report that constraint instead of inventing its state or assuming authorization from this file.

## Operating loop

1. **Observe / Discover:** Reconcile the latest DLE, source owners, current `main`, active PRs, exact heads, branch/worktree leases, Actions jobs and first-failure evidence before editing. Inspect rather than assuming the last transcript is current.
2. **Plan:** Claim a bounded, nonoverlapping READY batch in the DLE. Explicitly separate public-safe remote source/tests from local-host or protected-provider work.
3. **Act / Apply:** Work on a topic branch, keep a clean and attributable commit trail, continuously fetch and reconcile remote changes, and push tested coherent increments. Do not overwrite another actor's branch or discard dirty worktrees.
4. **Verify:** Record exact source SHA, test environment, successful and failed checks, observed behavior, unsupported cases and unknowns. In-progress, skipped, cancelled and timed-out checks are **not** PASS.
5. **Reconcile / Close:** Update the owning DLE and PR with verified heads, evidence, first failures, blockers, rollback and a concise next baton. No manual copy/paste of chat-state packets between actors.

## Responsibilities and authority boundaries

- **This repository** owns the standalone read-only Go application, browser interface, HTTP API, CLI, publicly releasable synthetic fixtures, candidate TrueNAS application source, and source-safe public CI.
- [bitmagnet-tools](https://github.com/mark-e-deyoung/bitmagnet-tools) owns the product DLE and existing local PowerShell/feed integrations; it is *not* a second copy of this Go application.
- The private Concept Search Adapters and Concept Policy Engine repositories own shared source acquisition, native evidence custody, multilingual concepts, typed relationships, critique, review and publication. BCE displays provisional evidence; it **does not** assert canonical semantics, learn a separate user preference model or apply an enforcement policy.
- The TrueNAS App Foundry owns reusable packaging and lifecycle acceptance. A source render or ephemeral Compose success is not native TrueNAS installation or production admission.
- Respect human **GUI/accessibility**, automation **CLI/API**, and reasoning-agent **machine-readable** journeys as three views over consistent state and permissions. Do not advertise MCP, real-device qualification, or capabilities that have not been implemented and evidenced.

## Safety and source custody

BCE concept search is read-only: no Bitmagnet database writes, unsolicited imports, reindexing, DHT/crawler mutation, torrent payload acquisition, live host modification, unapproved external provider calls or public exposure of an unauthenticated interface. Keep source claims, query languages, translations, empty results, contradictory evidence, source ancestry and review state distinct. An absence of hits is not proof of absence.

Never export private code, raw indexed corpus titles or IDs, local network layout, credentials, personal query history or protected source artifacts into this public repository or public GitHub Actions. Public synthetic examples must be labeled synthetic; source-grounded findings need exact attributable provenance. Follow the owning DLE's current security, release, preference and semantic gates.

## Build and qualification

The root application is a Go standard-library module. From the root, under the currently qualified Go toolchain:

```sh
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test ./...
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go test -race ./...
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOFLAGS=-mod=readonly go vet ./...
node web/query_state.test.mjs
node web/ux_contract.test.mjs
```

For full browser and accessibility journeys, use the existing `package.json` scripts and `.github/workflows/` workflow contracts, pinned dependencies and isolated fixtures. A nested research module is **not** qualified by root `go test ./...` alone; test each nested module explicitly. Check exact workflows and head receipts before claiming full qualification. Public standard GitHub Actions runners are preferred for nonsecret disposable tests; do not spend private hosted minutes or allow test fixtures to contact protected systems.

Keep source-only, full browser, real Bitmagnet upstream and TrueNAS lifecycle assertions independent. Stop at the owning DLE's current merge, production deployment, CPE release and native target holds; routine research and passing unit tests cannot lift them.
