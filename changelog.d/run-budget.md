### Added

- `run_budget.py` PreToolUse hook stops the whole run on a `.perun-stop` file, `PERUN_KILL=1`, or a turn, input-equivalent token or wall-minute cap in `.perun/run-budget.json`. Every cap defaults to 0 (off), so interactive sessions are never stopped; a missing or malformed config stops the run. The opt-in review workflow template reads the `PERUN_KILL` repository variable (#2512).

size-budget-raise: .claude/skills/agentic-delivery/references/host-enforcement.md 44913→45684 the run_budget kill-switch and budget-cap bullet
