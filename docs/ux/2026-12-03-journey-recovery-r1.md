# R1 human experience recovery — 2026-12-03

## Scope and baseline

Exact source parent `9ff10708eee5507a6fcbd322e0d4e8174821b318` (public draft #130); main at discovery c2998a8b0d7a815a3dc2af0248dcfa52f78f4143. Existing #130 graph and file-list evidence work is retained. The currently installed image and its actual commit have not been independently observed. No backend/API/CLI contract changes, CPE policy writes, external requests or deployment are authorized by this increment. 

## Heuristic findings and corrections

- H1: decorative hero, research copy and distant submit create avoidable first-screen friction. Remove the illustration, compact the heading and place search action adjacent to the input, before optional configuration.
- H2: language/media/sort hidden under advanced controls. Move common filters next to the search input; preserve exact request IDs and semantics. Keep provider opt-in and technical filters in the disclosure.
- H3: fixed three-column results force narrow, hard-to-scan cards and obscure the track partition. Use a single readable result stream, explicitly labeled direct-only/shared/expanded-only groups. Native radio selection filters presentation only, not retrieval. Default all; reset on explicit new request. Preserve match provenance, unknown values and separate external evidence.
- H4: independent web evidence is distant from the results. Relocate next to results, separate from local groups. Preserve no-result/nonabsence warnings.
- H5: technical developer links and raw evidence compete for attention. Keep machine access discoverable in native disclosure. No new control plane, storage or implicit provider requests.
- H6: sticky navigation risks obscuring keyboard focus, especially when wrapping. Use nonoverlapping header and responsive layout, maintain skip link, theme and native semantics.
- H7: existing test coverage measured controls and limited flow; add first-viewport task and group-selection assertions with screenshot captures per engine. Existing tests remain required. These are source-derived hypotheses until executed; not an observed browser pass.

## Design guidance / source sweep

- Apple HIG Searching: https://developer.apple.com/design/human-interface-guidelines/searching (primary location, scope, refinement, history privacy).
- Apple HIG search fields: https://developer.apple.com/design/human-interface-guidelines/search-fields (prioritize results, scope and tokens).
- Apple design principles: https://developer.apple.com/design/human-interface-guidelines/design-principles (clear hierarchy, agency, recovery).
- WCAG 2.2: https://www.w3.org/TR/WCAG22/ (reflow, focus, contrast, status, target size, keyboard). Automated axe is necessary not sufficient.
- Exploratory workflow: Marchionini, Exploratory search: from finding to understanding, CACM 49(4), DOI 10.1145/1121949.1121979; task pattern overview/refine/inspect/pivot. Use browse, search and compare as complementary—not forced modes.

## Journey matrix / release gates

1. Known title: enter query, search once, immediately scan result groups, inspect a record/provenance; no need to expand advanced controls.
2. Refine: use visible media/language/sort, optional numeric/source constraints; show active filters and exact scope. R1 moves controls, R2 must add visible removable active-filter tokens with scope semantics.
3. Explore: browse local pinned CPE concepts, follow labeled relationships, stage inclusion/expansion, return to search and explicitly execute; no provider call on navigation.
4. Compare: show direct-only, shared, expanded-only; no duplicated hits or unsupported relevance ranking. R1 provides group selector; R2 must add unified result list and meaningful compare view.
5. Inspect: retain original source ID, nullable metadata, query terms, file-evidence outcomes and contradictions. R2: record detail view, keyboard focus return and persistent exploration context.
6. Multilingual sweep: explicit scope, preview, separate external consent, per-term failures vs completed zero results; R2: human-readable summary, progressive disclosure and cancellation/recovery instead of raw JSON wall.
7. Automation: API/CLI contract, no changes in R1; later prove browser requests vs CLI against exact Go service.
8. Reasoning actors: capability discovery, structured errors, receipt replay, no semantic promotion; same authority. VLM assessment is independent from implementation and must consume source-pinned actual screenshots.

## Qualification campaign

Use existing public full UX workflow with isolated synthetic fixtures: Chromium, Firefox, WebKit desktop and touch mobile, macOS WebKit, iOS simulator, axe, Lighthouse, keyboard, 320 CSS px, light/dark/system. Existing suites must not be weakened to pass; update only changed expected semantics. New cross-engine scenario captures first viewport, results, shared view and dark state, asserts action in first viewport, no extra POST for view switch and reset, zero page overflow. Existing fixture is NOT live Bitmagnet. Capture original and candidate under identical fixtures and viewport; record exact commit, browser/version, task, screenshot SHA, DOM/AX trace, outcome. Distinguish source checks, fixture browser, real Go service, actual deployed device, and independent visual review. 

Independent VLM rubric: judge actual screenshots at 320, 390, 768, 1024, 1440 widths; score task discoverability, hierarchy, readability, density, clipping, focus/interaction affordance, source/consent clarity, empty/partial/error recovery, multilingual script legibility, visual consistency (0 broken, 1 major, 2 minor, 3 pass). Each finding needs screenshot ID, region, severity, observed vs inferred, corrective suggestion and confidence. Blind/randomize baseline vs candidate; two independent reviews if available; retain disagreements, deterministic checks and human acceptance. No private corpus/screenshots to external models. Unknown or absent visual review is not PASS. Model Spelunker task definition/evidence registration before claiming qualified model; bounded paced free-tier usage only where authorized.

## Next critical sequence

R1 candidate + evidence → reconcile #130 and other drafts (#91/#94/#123) without cherry-picking away fixes → R2 genuine task-oriented navigation/search workspace + unified list/detail + accessible facets → isolated actual Go/API/CLI differential and cross-engine/visual replay → local read-only deployed-build canary with private VLM/device/assistive technology → owner release/deployment decision. Do not equate fixture PASS with native TrueNAS readiness. Maintain separate DLE claim and immutable source/fixture pins. 
