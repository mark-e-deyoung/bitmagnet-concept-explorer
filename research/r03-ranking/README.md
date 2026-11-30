# Ranked retrieval evidence — synthetic research

A small standard-library oracle for complete, independently frozen judgments. It reports lower and upper relevant counts at k over all orderings of a tied positive-score group, the total relevant denominator, and the number actually returned. Nonpositive scores abstain; they are never padded into the ranking. For total=0, recall is undefined; report returned count as a false-hit/abstention diagnostic instead. Scores are caller-supplied integer ranks, not a model, threshold selection, or calibration. A score tie does not establish semantic equivalence.

Run from the repository root: go test -count=1 ./research/r03-ranking. Synthetic IDs only, no network, models, private fixtures, corpus, CPE authority, or production changes. Compare against a full real evaluation only after frozen judgments and provider admission; this is not a claim of retrieval performance.
