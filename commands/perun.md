---
description: Print the weekly value receipt (PRs, lead time, gates, findings, tokens, spend)
argument-hint: "[--session JSONL] [--baseline N] [--spend EXPORT] [--findings FILE] [--holds FILE]"
disable-model-invocation: true
---
Run `python3 <agentic-ceo>/scripts/weekly_receipt.py $ARGUMENTS`, where `<agentic-ceo>` is the skill directory (`.claude/skills/agentic-ceo` in a script install; under the plugin directory in a plugin install), and show its output verbatim.
Each line names its source; "unknown" means no data was supplied or readable. Do not fill gaps with estimates.
It reads GitHub, read-only, with the user's `gh` login. This is an opt-in primitive: nothing runs it automatically except `/perun:perun-run`, at its end.
