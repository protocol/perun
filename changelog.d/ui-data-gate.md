### Fixed

- `train_land.sh` has an opt-in `UI_DATA_GLOBS` gate for data or config files that feed rendered pages. A train touching such a path is refused (exit 7, nothing built) when `BROWSER_CMD` is unset or `skip`, and otherwise skips the disjoint, one-PR and solo fast paths so the union's browser gate runs, with the matching `#<pr> <path>` lines exported as `UI_DATA_PATHS` A PR whose file list cannot be read counts as touching page data (fail closed) (#2209).

size-budget-raise: .claude/skills/deep-code-review/references/merge-operations.md 79814→80035 the UI-data bullet in the browser-proof section
