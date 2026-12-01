### Fixed

- Lane branches get no upstream: `lane_worktree.sh` creates them with `--no-track`, so a git config that cannot be locked (sandboxed sessions) no longer leaves a branch without a worktree, and the branch hygiene reference pushes without `-u` (#2554). Test: `test_lane_worktree_notrack.py`.
- A lane tree is removed when every commit of its HEAD is on a remote-tracking ref, so trees without an upstream are still cleaned up (`handback_cap.py`). Test: `test_lane_worktree_reap.py`.
- Fan-in counts runtime imports only: type-only importers are listed on a separate line, and a fan-in comparison across two commits classifies each file that left before crediting decoupling (#2624). Eval: `fan-in-runtime-imports-only`.

size-budget-raise: .claude/skills/deep-code-review/references/code-structure.md 6449→7326 runtime-only fan-in rule
