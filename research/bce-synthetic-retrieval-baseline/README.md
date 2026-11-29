# BCE multilingual retrieval baseline (public synthetic RDTE)

Isolated Go-stdlib baseline compares literal preferred-label lookup with language-scoped alternate-label expansion. Run `go test ./...` and `go run . -fixture fixture.json` from this folder. It makes zero network, model, provider, Bitmagnet, CPE, or production requests.

All fixture queries and EN/DE/TH/ZH/JA lexical strings are **synthetic/unverified illustrations**. This is NOT a source-backed lexicon; never promote it to CPE. DHT node and torrent peer remain distinct. The impossible query deliberately reports a no-result and lowers recall; its purpose is negative-path qualification, not real-world retrieval measurement. Precision@3 uses a fixed denominator of three. The lexical scorer uses exact single-token matching or complete multiple-token matching to avoid false substring equivalence.

The next bake-off must introduce separately source-bound held-out native-language cases, explicit false-friend negatives, script-aware tokenizers, approved offline multilingual embedding and hybrid candidates, resource/latency measurements, and pinned reproducible cloud receipts. No workflow is introduced; qualify public source only on a permitted free public runner after inspecting existing trigger policy. Owning DLE: https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18
