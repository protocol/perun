### Added

- On Linux x86_64 without Homebrew, the line `provision_tools.sh --print` prints now installs gitleaks, trufflehog, semgrep, trivy, osv-scanner, bandit and ruff: four checksum-checked downloads into `~/.local/bin`, and pipx, `uv tool` or a virtual environment for the other three. You still run that line yourself.

size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 74824→75011 names the Linux downloads and the test that keeps their pins equal
