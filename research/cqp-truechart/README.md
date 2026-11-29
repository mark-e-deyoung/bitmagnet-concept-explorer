# TrueNAS CQP opt-in wizard — public source-only RDTE

This public research extension adds wizard-visible, default-off configuration for BCE's existing local-only SearXNG read-only endpoint. It does **not** install or configure a SearXNG application or place a search-engine credential in a public chart. BCE's original Basic Auth, read-only root filesystem, resource limits and private Bitmagnet GraphQL input remain unchanged.

CQP can only be enabled if the operator supplies a **private Bitmagnet GraphQL URL**, a **private HTTPS browser-facing BCE workbench URL**, and keeps the BCE network port in **container-only exposed mode**. A published host port with CQP enabled is refused at render time; the BCE application itself remains the final authority for validating private UI URLs and caller addresses. A separate local SearXNG service must have authenticated private access and no unintended public-provider fallback.

The hosted test uses pinned upstream truenas/apps source commit `77058ecb5b28199f35150912cacb13283a6fb244` / `ix_lib 2.3.18` to render basic default-off, enabled synthetic, and three intentionally invalid CQP test values. Successful outputs are checked for exact environment keys, unchanged user auth and absence of host-port publishing. Negative render errors must contain the expected specific guard. No physical TrueNAS deployment or CPE semantic promotion is claimed.

Source ownership: BCE #18, CPE #202 and CSA #141. Local actor retains private TrueNAS networking, current app resources, provider credentials, actor identity and all host/Foundry operations. This wizard option is deliberately conservative: direct host publication of the CQP route is NOT admitted at this stage; it needs independent TLS, proxy, audience, source authorization and HIL acceptance.
