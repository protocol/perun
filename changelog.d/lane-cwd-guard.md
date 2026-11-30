### Added

- New `lane_cwd_guard.py` PreToolUse hook denies edit tools and git write commands aimed at a main checkout by a subagent that earlier worked in a linked worktree, so a resumed lane cannot stage files in the shared checkout. Best effort, not a boundary. Wired into the operating-layer template, guard registry and doctor hook list (#2536).
