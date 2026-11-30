### Changed

- `lane_guard.py` prints `LANE_GUARD OK (occupancy scope: own process tree only): ...` when the `lsof` occupancy scan saw only the caller's own ancestors and descendants (a per-command sandbox hides every other process), so the hand-back states what was and was not checked.
- The lane preamble gives fix lanes a read-only first step (locate the change, list the files, contracts and recorded decisions it touches) and stop conditions: shared semantics or contract change, a reversed recorded decision, overlap with files open PRs change, or work beyond the brief's scope.
- The lane preamble says each tool call is a fresh shell and tells lanes to use absolute paths or `${VAR:?}` in write targets.

### Added

- `destructive_guard.py` warns (a `PreToolUse` `additionalContext` message the agent sees; the command is still allowed, and a failure in the check adds no warning) when a redirect (`>`, `>>`, `2>`, `&>`), a `tee`/`mkdir` argument or the destination (last argument) of `cp`/`mv` starts with a variable (`$V/`, `${V}/`, `"$V"/`) that is neither assigned earlier in the same command (`V=`, `for V in`, `read V`, `select V`) nor set in the hook's environment.
- `lane_liveness.py` labels the `/proc` fallback scan with the same own-process-tree note as the `lsof` scan.
- `scripts/test_lane_safety.py` covers the stdout JSON, each new target form with a positive and a negative case, the `lsof` to `lane_guard` label chain, descendant exclusion, and the preamble lines.
