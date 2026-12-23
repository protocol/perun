### Changed
- A red CI run names every failed test of a `perpr` leg and every failed case of the gate suite: a leg runs the rest of its tests after a failure, and both list the failed names last. The evals step and the cheap step of the CI workflow still stop at their first failure.
- `org_settings_audit.py`: it reads every page of installed apps, reports a missing or unknown allowed-actions value as not checked, refuses an API address that is not https (plain http only for localhost), stops a slow request after 60 seconds, and exits 2 when `gh` is missing.
- `outcome_claim_guard.py`: the warning about unmeasured outcome claims no longer fires on a finished document ("the audit is done"), a small edit ("fixed one error"), triage of "already fixed" issues, or a count of merged pull requests beside an open backlog.
- The CI test-time table is rebuilt from a current run, so the parallel legs are balanced again.

### Fixed
- `clean_finished.sh`: it asks every remote which branches it holds now, so a branch that is gone from the server no longer counts as pushed and its worktree stays; no remote-tracking ref is changed. When a remote does not answer, or a fetch refspec is a mirror, it removes nothing. After a worktree is removed, its local branch goes too when the pull request is merged at the same commit; name and commit are printed.

### Added
- `land-release.sh publish` lists open issues without a milestone. It never fails on them.

size-budget-raise: .claude/skills/deep-code-review/references/merge-operations.md 81915→81967 cleanup also deletes a merged local branch
