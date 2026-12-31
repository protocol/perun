### Added
- `scripts/ci-gates.sh rules`, run from a clone of Perun (the installer does not copy it) against your project, now also reads your `AGENTS.md`: a MUST, NEVER or ALWAYS rule there must name the script that enforces it or be marked advisory, and a rule number used twice under one heading fails.
