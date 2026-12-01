### Added

`union-check.sh` now names which waiting heads a union-only failure needs: after `<gate> FAIL union-only` it prints one `<gate> FAIL <head> with <partners>` line per needed head, found by re-running the gate once per head with that head left out (#2560).

size-budget-raise: .claude/skills/agentic-delivery/references/merge-queue-worktrees.md 49040→49228 one doctrine sentence naming the leave-one-out partner lines
