### Fixed

- `surface_check.py deps` now runs `npm install-scripts ls --json` for an npm project and fails naming every installed package (direct or transitive) whose install script is neither approved nor denied in `allowScripts`, so a dependency bump that leaves a pinned approval stale no longer passes silently. Only directories holding a changed manifest or lockfile are checked. It prints one `COULD-NOT-CHECK` note per directory where npm is missing, lacks the command, fails, times out or prints non-JSON; that directory passes. The supply-chain guidance now says to re-pin approvals in the bump PR and to review the diff of `npm install-scripts prune` (#2555).

size-budget-raise: .claude/skills/deep-code-review/references/appsec-supply.md 11005→11190 one rule: re-pin install-script approvals in the bump PR
