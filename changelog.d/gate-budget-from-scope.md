### Changed
- agentic-delivery: merge-queue-worktrees gains a gate-budget paragraph (one source, scope-derived, host p95 pre-check, receipted); `merge_train.py verify` now takes its default `--budget-min` from policy `train_budget_min` (or `$TRAIN_BUDGET_MIN`) like `train_land.sh`. New eval `gate-budget-from-scope-and-host`.
size-budget-raise: .claude/skills/agentic-delivery/references/merge-queue-worktrees.md 49609→50370 gate-budget pattern paragraph (#2673)
