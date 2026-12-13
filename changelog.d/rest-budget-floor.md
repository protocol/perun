### Added
- agentic-delivery: `gh_rest.py --rate-floor [N]` reads `gh api rate_limit` (not counted against the primary REST budget) and exits 1 when core remaining is below the write reserve (default 1000), so a bulk job stops between batches; at remaining 0 it prints the reset time from that read and says not to retry before it. The code-host budget rule in `fanout-host-sizing.md` now points at it. GitHub facts logged in `docs/standards-index.md`.
size-budget-raise: .claude/skills/agentic-delivery/references/fanout-host-sizing.md 52549→52736 pointer to the rate-floor check
