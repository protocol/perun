- JavaScript and TypeScript findings can now be marked `corroborated`: njsscan and CodeQL rows carry the CWE number their own rules name. Two tools that run one engine (njsscan, mobsfscan or Opengrep beside semgrep) no longer count as agreeing. ESLint security rows name no number, so they never get the `corroborated` tier (the "[corroborated by: ...]" text for two tools on one line can still appear on them) (#2460).

size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 78587→78976 what the corroborated mark means
