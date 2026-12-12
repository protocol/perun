### Added
- agentic-delivery incident-response triage: before calling a failing probe a regression, rerun it like for like (same credential class, environment, route, method and header names as the last passing run). New `like_for_like.py` compares two run records and lists the fields that differ (exit 0 same, 1 differ, 2 bad input).
size-budget-raise: .claude/skills/agentic-delivery/references/incident-response.md 13056→13514 like-for-like triage rule
