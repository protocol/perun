### Fixed

- CI runs every live semgrep rule test. A test carries the line `# semgrep-live-test`, and
  `scripts/semgrep-live-tests.sh` runs all of them; with `REQUIRE_SEMGREP=1` a missing semgrep fails instead of skipping,
  and a test that reports a skip counts as failed.
- `perun.js.unsafe-api-consumption` now sees `await (await fetch(url)).json()` and `.text()`, inline or through a
  variable. A variable reassigned to a clean value is not reported after that; a sink before the reassignment still is.
- The `migrations`, `alembic/versions` and `pages/api` path excludes of three JavaScript and Python rules now also apply
  below the repository root.
- The land-release identity test no longer rewrites tracked files.

### Changed

- The `real-hub` CI job runs in three legs; `scripts/test_class_seeds.py` accepts `SHARD=i/n`.
