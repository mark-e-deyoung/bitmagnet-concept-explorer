# BCE synthetic multilingual label-lookup baseline

This isolated Go-stdlib research tool compares lookup against the first label in
each requested language with lookup against all labels in that language. All
EN/DE/TH/ZH/JA strings and relevance judgments are **synthetic, unverified
illustrations**. They are not a source-backed lexicon, held-out retrieval corpus,
human preference dataset, or CPE semantic authority.

From this module directory:

```sh
go test -count=1 ./...
go vet ./...
go run . -fixture fixture.json
```

The program performs no network, model, provider, Bitmagnet, CPE or production
requests. A built executable accepts an absolute `-fixture` path from any working
directory. Its two JSON reports include definitions, case kinds and per-case
outcomes. This nested module has its own `go.mod`: running `go test ./...` from
the repository root does **not** qualify it.

## Matching and normalization contract

Matching requires equality of the complete normalized token sequence against a
stored label. The `literal` mode uses only the first label; `alias` uses all
labels. It does not reorder, repeat, drop or add query tokens to broaden a match.
Labels remain scoped to the explicitly requested language; there is no fallback
to another language. Equal scores use concept-ID ordering, and at most three
concepts are returned.

Normalization applies Unicode lowercase, keeps Unicode letters/numbers/combining
marks, and treats other characters as separators. Combining marks such as Thai
tone marks are preserved. **NFC/NFKC, full Unicode case folding, transliteration
and script-aware word segmentation are not implemented.** Thus canonically
equivalent composed and decomposed strings can still differ. This is an explicit
limited baseline, not a claim of complete multilingual normalization.

## V2 judgments and metric definitions

The fixture schema is `bce-synthetic-retrieval-v2`. Every case explicitly declares
`kind: answerable` with at least one relevant concept, or `kind: unanswerable`
with an empty relevant set. Unknown IDs, duplicate case/concept IDs, duplicate
judgments, and overlap between relevant and forbidden judgments are rejected.
The earlier v1 schema is rejected rather than silently changing its metric scope.

| JSON metric | Definition |
| --- | --- |
| `recall_at_3` | Macro average of relevant hits / relevant concepts over **answerable cases**. |
| `precision_at_3` | Macro average of relevant hits / **3** over **answerable cases**. This retains the fixed cutoff denominator even when fewer results are returned. |
| `precision_among_returned_at_3` | Total relevant hits / total returned results across **all cases**, including false positives on unanswerable cases. |
| `unanswerable_accuracy_at_3` | Fraction of unanswerable cases returning zero results. |

A metric with no applicable denominator is JSON `null`, not zero or perfect
performance. Counts report answerable abstentions, correct negative abstentions,
negative false-positive cases/results, total returned results and explicit
forbidden-concept hits. Correct negative abstention does not lower positive-case
recall. A result returned for an unanswerable case never earns a relevant hit.

The fixture includes the DHT node versus torrent peer distinction and a genuine
zero-relevant-result control. The alias mode's gains are constructed examples of
stored-label expansion; they are not evidence of generalized search quality or
learned preferences.

## Explicit hosted qualification step

Within the existing source-only workflow, run the nested module explicitly after
checkout/toolchain setup. For example:

```yaml
- name: Qualify synthetic retrieval module
  working-directory: research/bce-synthetic-retrieval-baseline
  run: |
    go test -count=1 ./...
    go vet ./...
    go run . -fixture fixture.json > "$RUNNER_TEMP/bce-synthetic-retrieval.json"
```

Retain that JSON through the existing admitted artifact mechanism and record the
exact source head. The existing source-only workflow runs this module in an independent job with no
root-test dependency. Its artifact retains the exact source commit, toolchain,
fixture hash and report through a pinned upload action. It uses the existing
public pull-request trigger; no manual dispatch is added. Root-module green jobs
do not substitute for this module's execution, and root failures do not skip it.

Future comparisons need independently source-bound, held-out native-language
cases, appropriate normalization/tokenization candidates, actual relevance
judgments and resource measurements before any broader claims. Owning DLE:
https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18.
