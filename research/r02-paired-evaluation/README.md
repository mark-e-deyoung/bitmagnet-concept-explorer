# R02 paired evaluation canary

Synthetic-only Go package under internal/research/pairedgate. The existing root Go test workflow discovers it. Run go test ./internal/research/pairedgate and go vet ./internal/research/pairedgate.

Compare two complete outcome sets against the same predeclared case IDs, audience, locale and expected terminal status. Reject unknown/duplicate/missing cases and invalid step counts; refuse any correctness regression even if aggregate accuracy improves. Step counts are descriptive only; candidate-for-review is not approval. Fixtures are constructed outcomes, not measured browser, model, provider, accessibility or corpus results.

Next adapter rep (private local execution only): pin source revision, CPE projection digest, corpus fixture digest, model/quantization and prompt digest; retain exact task oracle, arm assignment, typed outcomes and evidence references. Generate proposals from local reasoners, not oracle labels; use independent deterministic validation. Obtain real browser/API/CLI/agent traces and separate authenticated human feedback when needed. Reuse CPE proposal/intake/critic and existing BCE contracts. Do not treat source failures as genuine empty, infer semantic truth from model agreement, or auto-promote. No provider budget expansion, new scheduler or learner, live writes or canonical publication from this package.

Independent work: existing accessibility/browser fixtures and native contract adapters; local host-only model/corpus/assistive-device execution. Sequential: freeze held-out oracle and evidence manifest before running either arm, validate both, compare, reconcile DLE. Public fixtures contain no local corpus or private semantic data.
