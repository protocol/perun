### Added
- The agent-injection check now reads agent command files, scheduled jobs and scripts that start an agent, not only GitHub workflows.
- `agent-file-untrusted-input`: the agent reads text that others write and has rights to run commands, change files or publish.
- `agent-file-no-tool-list`: the agent reads text that others write and names no tools.
size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 75235→75663 says that agent-injection exists and names its rows
