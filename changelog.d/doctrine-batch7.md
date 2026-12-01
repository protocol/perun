### Changed

- `merge-operations.md`: the `pgrep -f` wait-loop bullet now covers a substring match ending the wait on a fork of the awaited process's parent (the fork keeps the parent's command line until it execs), with the cure (whole-command-line match or the started pid) and the regression-test window (#2621).
- `delivery-speed.md`: new bullet on shards sharing one build directory with an environment-hashed reuse key, with the serve-only, allowlist, re-check, alarm and cause-first retry cures and a three-shard test (#2620).
- `evals.json`: two seeded evals, `wait-loop-pgrep-fork-match` and `shared-build-dir-env-key-shards`.

size-budget-raise: .claude/skills/deep-code-review/references/merge-operations.md 80035→80777 pgrep fork-match addition to the wait-loop bullet
size-budget-raise: .claude/skills/deep-code-review/references/delivery-speed.md 7666→8907 shared build directory key bullet
