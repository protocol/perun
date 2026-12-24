### Fixed
- The organisation audit page names more unfinished checks instead of showing them as clean. A secret scan of the history that git ends with an error is a not-checked row (a git that the system kills leaves no message and is still not noticed), `REVIEW_SEMGREP_REGISTRY=0` is a not-checked row that names the pack, a summary with no repository says that none was checked, and a check stopped by its time limit reads "timed out".
- The page now rates findings of njsscan, mobsfscan, psalm, rubocop, tflint and trivy misconfigurations with the tool's own word.

### Added
- Each repository's result file of the organisation audit records Perun's version, its commit when known and a SHA-256 of the check scripts and rule files, in one `scan-info` row. The page prints version and value and says when they differ between repositories.
