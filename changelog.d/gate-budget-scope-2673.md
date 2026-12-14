### Added
- agentic-delivery: `merge_train.py verify --scope NAME` takes a subset gate scope's budget from the new policy key `train_scope_budgets` instead of the full-suite `train_budget_min`, and before the run prints a WARN when the budget is below the sum of this host's recorded p95 stage times (no record: warn and keep the policy value; unreadable record: usage error). Refs #2673.

size-budget-raise: .claude/skills/agentic-delivery/references/merge-queue-worktrees.md 50370→50853 the scope-budget and host p95 warning shipped in code replace the pattern-only paragraph
