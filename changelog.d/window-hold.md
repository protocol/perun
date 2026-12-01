### Added

- `host_probe.py --window-limit N` (same unit as `token_report.py --limit`) reads the active 5-hour usage window and its per-lane burn, prints the projected minutes to exhaustion with `SPAWN`, answers `HOLD window` when one more lane would empty the window before it resets, and `COULD_NOT_CHECK window` when usage is unreadable. Without the flag nothing changes. The fan-out policy's `tokens` dimension is left as a static lane cap (#2227).

size-budget-raise: .claude/skills/agentic-delivery/references/fanout-host-sizing.md 50877→51169 one line documenting the opt-in usage-window check (#2227)
