### Added

- `testing-situational.md` adds five bullets: a gate's failure comment quotes the first failing assertion (with redaction, a length cap, a type label for assertion-less failures and a per-signature flake sub-count); each new or changed browser test runs once under 2x CPU throttling before merge; the red-first proof runs in a throwaway worktree or copy, with a short-revert fallback that never spans a turn end, hand-off, commit or push; an acceptance item needs a committed test that goes red on removal; and a test double writes where the real tool writes. Four evals cover them (gate comment, throttle, red proof, acceptance map); the stub-output rule shares the positive-list eval.
- `reliability-error-handling.md` adds a section on building done, ran and skip sets from a positive list and on batched polls that must not swallow errors. Two evals.
- `concurrency-shared-state.md` adds a section: a modification-time window is not ownership; act on a recorded path list. One eval.
- `fanout-host-sizing.md` adds the code host's shared hourly API budget as a second ceiling: read the budget endpoint, keep a write reserve, poll with one GraphQL query, fail fast on a primary limit. One eval. The `gh` shim fail-fast change on a primary limit is not built; it stays open on #2654.

size-budget-raise: .claude/skills/deep-code-review/references/testing-situational.md 43585→47752 gate quote, 2x throttle, throwaway red proof, acceptance map, stub output path
size-budget-raise: .claude/skills/deep-code-review/references/reliability-error-handling.md 49556→51634 positive-list sets and batched poll errors
size-budget-raise: .claude/skills/deep-code-review/references/concurrency-shared-state.md 46294→47319 mtime window is not ownership
size-budget-raise: .claude/skills/agentic-delivery/references/fanout-host-sizing.md 51169→52549 code host API budget ceiling
