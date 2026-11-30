### Added

Four doctrine lessons, each with a seeded eval. The scorer code for #2576, #2521 and #2209 is not included, so those three issues stay open; the transcript-coverage check for #2534 ships as `read_coverage.py`.

- Data metrics: score a rate over exactly the review window, with the repo's own minimum run count (#2576).
- Parallel audit: build the to-read list from tracked files minus transcript-verified reads (#2534).
- Tool hub: fold a rediscovered finding into its original row (#2521).
- Release engineering: treat data that feeds rendered pages as UI-affecting (#2209).

size-budget-raise: .claude/skills/deep-code-review/references/data-metrics.md 6334→7137 one rate-window and minimum-sample bullet
size-budget-raise: .claude/skills/deep-code-review/references/parallel-audit.md 42336→42925 one transcript-verified coverage paragraph with its script pointer
size-budget-raise: .claude/skills/deep-code-review/references/release-engineering.md 31712→32103 one data-only UI lane bullet
size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 72787→73366 one finding-fold bullet
