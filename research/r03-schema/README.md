# Public v0.10.1 schema witness

The branch workflow runs on standard GitHub-hosted Ubuntu. It has independent jobs for the actual disposable Bitmagnet stack and BCE fault controls. Use the Actions UI or `gh run rerun <run-id>` to replay an exact recorded run. A commit pushed to the research branch starts both jobs on the new head. Inspect per-job outcomes and retained logs before using a receipt.

The runtime job uses the #112 public fixture and pins, starts an internal Docker network with no published ports, and exercises the served schema. The lifecycle script inserts and removes only fictional file rows in the disposable PostgreSQL container and restarts only its sibling Bitmagnet container. The workload uses search, tag and file reads. The separate fault job uses existing Go tests with synthetic upstreams.

The receipts cover ephemeral runtime behavior and deterministic tests. Production deployment and live corpus behavior have separate admission and evidence.
