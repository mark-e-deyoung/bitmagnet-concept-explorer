# BIF R05 — Independent public consumer cross-engine qualification

A public-safe **second consumer** experiment for BrowserParity [private #196](https://github.com/SemperSupra/BrowserParity-private/issues/196), linked to Bitmagnet product [#18](https://github.com/mark-e-deyoung/bitmagnet-tools/issues/18) and CPE #464. This tests **Concept Explorer's already-public synthetic UI**, not the private BrowserParity browser framework. It does **not** copy private humanization code, raw CPE concepts/lexicon, private source, session credentials, provider data or real user profiles into this repository.

The test uses the repo's existing loopback-only `scripts/ux/fixture-server.mjs` and a synthetic intercepted read-only query response. Run across Playwright Chromium, Firefox, and WebKit with a fixed Thai locale and Bangkok timezone. It compares an accessible native scripted fill/click with keyboard input/Enter for **identical semantic payloads**, and verifies one closed browser context cannot execute further effects. No external search engines, VPN, cookies, account automation, synthetic warmup site visits, spoofing or bot-challenge bypass.

```bash
npm install --package-lock-only --ignore-scripts --no-audit --no-fund
npm ci --ignore-scripts --no-audit --no-fund
npx playwright install --with-deps chromium firefox webkit
npx playwright test --config research/bif-consumer/playwright.config.mjs
```

**Gate:** A passing test would demonstrate an independently useful consumer-native browser interaction baseline across three engines, **not** acceptance of a shared BrowserParity `InteractionProfile`, native provider HIL, or proof of automated clients being perceived as human. The private profile schema, lifecycle/permission grants, and two-consumer conformance still require explicit independent qualification. No CPE, CSA, Bitmagnet or SupraGateway production changes.
