# Independent fixture-set oracle

A terminal response and even a caller-declared frozen fixture are insufficient to prove that the returned identities are the expected ones. VerifyFixture strengthens the existing reducer with a separately fixed complete expected-ID set, refusing nil and duplicate or empty identities, and distinguishes exact set match from mismatched or incomplete evidence. An explicitly empty oracle is allowed. A failed transport, unknown boundary or duplicate cannot be made complete by set equality. UnobservedExpected is a comparison against a controlled oracle, not evidence of absence from a live corpus.

Use go test -count=1 ./research/r03-page-receipts and go test -count=1 ./research/r03-ranking from the root. The companion rank test independently exhausts 5,184 combinations using all valid orderings of four artificial IDs. No live source, model, private input or accepted semantic data is used. This work does not implement a snapshot or cursor protocol.
