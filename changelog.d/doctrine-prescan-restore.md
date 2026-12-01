### Added

- Review doctrine: a commit hook's fast pre-scan must call the gate's own per-file function on each staged path under its real name and read its config from the index, never a parallel copy or another checkout; a pre-scan verdict that differs from the gate's is the finding (#2541). Eval: `prescan-parity-with-gate`.
- Review doctrine: when a resume or retry path restores saved state, list every reader of it and check each against the restore point, since a reader before the restore sees the fresh default (0/empty), which reads as green (#2526). Eval: `resume-restore-stale-default-reader`.

size-budget-raise: .claude/skills/deep-code-review/references/parallel-audit.md 40669→41150 the pre-scan parity clause on the canonical path-to-gate manifest bullet
size-budget-raise: .claude/skills/deep-code-review/references/reliability-error-handling.md 46842→47341 the restored-state reader check on the crash/resume item
