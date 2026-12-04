### Added

- `domain-j.md` extends the read-then-write test-double bullet to code that post-processes streamed server HTML: keep one fixture captured from a real streamed render with a late-resolving boundary, assert what a reader sees (no hidden ancestor, non-empty visible text), perform the reveal before stripping scripts, and run one real render when every test stubs the page. One eval.
- `reliability-error-handling.md` says a fail-closed preflight keeps fail-closed as the default but gets a supported per-run exclude option, validated against the known keys (unknown key is an error) and printed in the report and run summary. One eval.
- `testing-situational.md` adds a bullet on test gates that trust a runner's exit code: force a machine-readable reporter, fail on a missing summary, a top-level `not ok` without an unescaped TODO or SKIP directive, or failed or cancelled above 0, capture to a file, and run throwing-registration and failing-todo fixtures through every runner path and supported version. One eval.
- `leadership-status-update.md` requires a sidecar recipe per posted figure (query, snapshot rule and timestamp, posting command, target limits) so the next run compares like for like and checks limits before posting. One eval.
- `project-state.md` says a tracker issue filed from a ledger or inbox item carries the source id on its own line, the filing step refuses without it, and a loop-closing check lists ids found in no issue. One eval.
- `artifact-templates.md` (one-line pointer in `communication-structure/SKILL.md`) adds a four-kind sort of asks for a busy decider, labelled a pattern to try, with a kind-1 test, a stop rule per default, and days from plan sent to first work started as the measure. One eval.

size-budget-raise: .claude/skills/deep-code-review/references/domain-j.md 2823→3980 streamed-HTML test-double extension
size-budget-raise: .claude/skills/deep-code-review/references/reliability-error-handling.md 48991→49556 per-run exclude on a fail-closed preflight
size-budget-raise: .claude/skills/deep-code-review/references/testing-situational.md 42282→43585 exit-code-trusting test gate bullet
size-budget-raise: .claude/skills/communication-structure/references/leadership-status-update.md 2003→2481 sidecar recipe per posted figure
size-budget-raise: .claude/skills/agentic-delivery/references/project-state.md 7540→7970 source-id stamp at filing
size-budget-raise: .claude/skills/communication-structure/SKILL.md 7617→7802 pointer to the busy-decider ask sort
size-budget-raise: .claude/skills/communication-structure/references/artifact-templates.md 9828→11629 busy-decider ask sort
