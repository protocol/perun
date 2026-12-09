### Fixed
- `references/compose.md` step 5 is now a silent, tool-free self-check that every `code-review` finding keeps its CR line. It no longer tells the agent to pipe a temp file through `compose_check.py`, which caused permission denials in a traced review session. `scripts/compose_check.py` stays as an offline checker.
