### Added

- New `stamp_guard.py` PreToolUse hook denies a Write, Edit or MultiEdit that adds a wall-clock time to a `.md`, `.log`, `.jsonl` or `.txt` record unless the session transcript shows the agent saw that time (copied from a user message or tool result, or read from the clock within a short window), so recorded times are no longer written from memory. With no `transcript_path` it cannot check and allows the write; an unreadable transcript denies (#2472).

size-budget-raise: .claude/skills/INDEX.md 19839→19855 generated index lists the new hook script
size-budget-raise: .claude/skills/agentic-delivery/INDEX-scripts.md 19327→19468 generated script index lists the new hook script
