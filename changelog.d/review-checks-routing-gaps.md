### Changed

- `review_checks.sh` hands Docker Compose files (`compose*.yml`, `docker-compose*.yml`) to kics, so rules such as a mounted container socket apply to them. Expect hardening rows too: several MEDIUM rows per compose file.
- trivy is asked for development dependencies when it supports `--include-dev-deps`; npm and yarn rows carry ` (scope: dev)`.
- zizmor's `self-hosted-runner` audit is shown for changed workflows.
- `uv.lock`, `pdm.lock`, `Pipfile.lock`, `Gemfile.lock`, `bun.lock`, `packages.lock.json`, `gradle.lockfile`, `mix.lock`, `pubspec.lock` and `npm-shrinkwrap.json` are dependency-scanned, and named as not checked when no scanner read them.

size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 75011→75235 say what now reaches kics, zizmor and trivy
