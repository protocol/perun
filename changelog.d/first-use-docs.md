### Fixed

- First-use documents: the README and getting started send a diff to `/code-review` and a whole repository to a `FULL` audit, name the typed `/perun:` commands as plugin-only, and say that `install.sh` writes a block into `AGENTS.md`.
- `CONTRIBUTING.md` says where a Semgrep rule's test really runs, how to turn on the push hook, and that the land step is for maintainers.
- The leaders page gives the pilot's clone and install commands, names `/code-review`'s higher recall and where to ask, and corrects the claims about open models, the privacy gate and what Perun publishes without a human.
- README review numbers now state the lower strict recall and drop an unsupported comparison.
- `report-format.md` closes a code fence that was never closed; a new test keeps the fences of every `SKILL.md` and reference file paired. A whole-project report's final answer opens with its plain-language sections.
- The report linter accepts the verdict "Not ready to ship" that the opening section uses; it rejected it as a safety claim.
- The small-diff quick path no longer applies to high-stakes changes.
- Getting started says what a `FAILED` checksum line means and where an audit of many repositories starts.

size-budget-raise: .claude/skills/deep-code-review/references/whole-project-report.md 7053→7201 the final answer opens with the plain-language sections
size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 74485→74668 settings audit install flag and the token variable for private repositories
size-budget-raise: README.md 9726→10015 typed plugin commands, the AGENTS.md block and the exact review numbers
