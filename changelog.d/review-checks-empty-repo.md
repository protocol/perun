### Fixed
- review_checks: `--full` scans an empty repo (unborn HEAD, no commits) instead of failing with git exit 128 "ambiguous argument"; `--full --history` is covered by the same test.
