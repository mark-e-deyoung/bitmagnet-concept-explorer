# Research-only GitHub Actions path-filter smoke

This isolated, public, documentation-only change exists solely to qualify the `pull_request.paths-ignore: research/**` filters on draft PR #99's candidate base branch. It changes no application or integration logic and carries no private data.

Expected: public source-only synthetic qualification is eligible; the real Bitmagnet and TrueNAS ephemeral workflows are not launched for this pull request because all changed paths are under `research/**`. Record actual GitHub run observation before concluding; absence at one instant is not proof of permanent skip.
