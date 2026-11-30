### Fixed

- Lanes that hand back a patch now pin the base at lane start and cut with `git diff <pinned base>` instead of a movable remote ref, which silently reverted work merged during the run (#2540). The lane preamble and `verification-handback.md` say so, and the new `lane_patch.py check` refuses a patch that does not apply to the pinned base (a reversal of later additions, deletions, renames or binaries) or touches files outside the declared scope.

size-budget-raise: .claude/skills/agentic-delivery/references/verification-handback.md 61252→62305 new section on pinning the lane patch base at lane start
