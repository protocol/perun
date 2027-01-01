---
description: Print the weekly value receipt (PRs, lead time, gates, findings, tokens, spend)
argument-hint: "[--session JSONL] [--baseline N] [--spend EXPORT] [--findings FILE] [--holds FILE]"
disable-model-invocation: true
---
Run `python3 <agentic-ceo>/scripts/weekly_receipt.py $ARGUMENTS`, where `<agentic-ceo>` is the skill directory (`.claude/skills/agentic-ceo` in a script install; under the plugin directory in a plugin install), and show its output verbatim.
Each line names its source; "unknown" means no data was supplied or readable. Do not fill gaps with estimates.
It reads GitHub, read-only, with the user's `gh` login. This is an opt-in primitive: nothing runs it automatically except `/perun:perun-run`, at its end.
In a plugin install each review with counted severities is recorded, and the card ends with this project's recorded reviews and guard counts. The record is `~/.cache/perun/reviews.log` (numbers, times and hashes only). `PERUN_VALUE_LINE=off` switches it off; `PERUN_VALUE_LINE=on` also prints one line after a review (findings, unrun checks, and for this turn the time and `k tokens (cache reads count a tenth)`), not yet tried in a live session. The project hash in the guard log is switched off by `PERUN_RAIL_LOG=off`.
