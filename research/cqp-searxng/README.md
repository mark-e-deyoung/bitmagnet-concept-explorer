# SearXNG `json_engine` to a synthetic BCE RDTE

**Public-safe hermetic fixture**, not a production authentication configuration. It pins the official SearXNG container image and configures a single optional `cqp bitmagnet` engine with `!bm` shortcut. The engine points only to a synthetic, read-only BCE-shaped JSON GET endpoint on a disposable Docker `--internal` network. It does not contact Bitmagnet, DHT, outside web engines or catalogs. No SearXNG port is published to the runner host; assertions execute inside its own container.

The black-box test checks JSON engine result mapping, empty hits, Thai Unicode, fullwidth identifiers, leading zeros, and HTTP 503 error behavior. It never asserts that these prove a true production BCE route, authentication, VPN, global privacy isolation, or the complete CPE/CSA semantics. The fixture secret key is deliberately unsafe for production.

Run on a disposable Linux host with Docker permissions or through the dedicated public CI workflow:

```sh
bash research/cqp-searxng/run-rdte.sh
```

All traffic in this RDTE is on the isolated internal Docker network; only the SearXNG UI binds 127.0.0.1. A separate local-only evaluation and independent owner acceptance are required for real Bitmagnet v0.10.1, private CPE/CSA and Foundry native deployment. Coordinate through the [BCE DLE #18](https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18).
