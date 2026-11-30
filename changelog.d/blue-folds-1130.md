### Fixed

- `veche.py` now records a dropped evil twin's real stop reason (for example `cmd exit 2` or `cmd timeout`) instead of always `unparseable or empty dissent`.
- `share_learning.py` docstring lists the flags the CLI accepts (`--allow-repo`, `--send`) and no longer names a `--dry-run` flag it rejects.
- `audit_sweep.py` gap-cause test uses the real emitter texts from `review_checks.sh`; `tool-hub.md` names the file and `<n> not-checked: <class> <k>` columns of GAP/ENVGAP rows.
- size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 72655→72789 GAP/ENVGAP row columns named in the audit sweep entry
