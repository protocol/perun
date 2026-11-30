### Fixed

- `sandbox_probe.py` no longer tells the reader to add a `gh` exclusion that the settings it can read already list. In that case the `FAIL gh` line says a script cannot use the exclusion and to run `gh api rate_limit` as its own command; the exit code is unchanged. Tests in `scripts/test_sandbox_probe_gh_fix.py`.
