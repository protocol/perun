### Added
- deep-code-review DIFF path: when the `code-review` skill is available it runs first (args `high`); its findings are numbered CR1..CRN, each re-derived from the code and labelled CONFIRMED or UNCONFIRMED, none dropped, merged into one list with the reviewer's own findings. Off with "no compose" or `PERUN_COMPOSE=0`. New `scripts/compose_check.py N < list` exits 1 when any CR index is missing.
- size-budget-raise: .claude/skills/deep-code-review/SKILL.md 2995→3680 compose step on the DIFF path
