### Added

- `testing-situational.md` says a guard's skip env var or command override is a bypass, and a shared test helper that sets it voids every test reaching the guard; it requires one test per outcome (pass, refuse, could not run) against stubbed tools with the variable unset, pinned tool paths, and remaining operator switches listed with a reason. One eval.
- `verification-handback.md` says a re-cut of a reviewed fix names the review's mutant set and hands back "killed X of Y", the coordinator refuses a lower count, and a gate-rejected test value gets an exact reviewed gate entry landed first. One eval.
- `merge-queue-worktrees.md` (affected-only selection) says a per-change check must never cap the selector's run-everything fallback list (full suite, or a visible skip with the reason) and judges each failure against a base-branch run, reporting one already red there as pre-existing. One eval.

size-budget-raise: .claude/skills/deep-code-review/references/testing-situational.md 41728→42282 one guard-bypass bullet and one trigger phrase
size-budget-raise: .claude/skills/agentic-delivery/references/verification-handback.md 62305→62757 one re-cut kill-count bullet
size-budget-raise: .claude/skills/agentic-delivery/references/merge-queue-worktrees.md 48157→48515 extend selector fallback line, add base-baseline item
