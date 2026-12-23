### Fixed

- The rate-limit probe no longer reports a missing limit when its GET requests never reach the endpoint (only 401, 403, 404 or 405); every verdict names the method sent, and the new `--data JSON` option probes with POST on a local app.
- A whole-project scan with full history now shows more than 3 lock leads from migrations with no commit dated in the last 90 days as one count row; diff reviews are unchanged.

size-budget-raise: .claude/skills/deep-code-review/references/dynamic-probe.md 2095→2631 documents --data, its warning and the not-checked verdict
size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 74668→74887 documents the old-migration count row
