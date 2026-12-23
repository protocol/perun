### Fixed

- `run-ci-tests.sh --affected` no longer runs for hours on a very large change. Matching is one pass, and above `PERUN_AFFECTED_MAX` files (default 2000) it says so and selects every test.
- `--affected` now also runs the tests that read the whole tree, so fewer failures show up only in CI. Two slow ones, `standards-coverage.sh` and `conflict-free-prs.bg.sh`, are left to CI and named.
- Guard and secret-rule tests time processor seconds instead of clock seconds, with the same limits, so a busy machine no longer fails them.
- The ceiling for false positives in the tool-only benchmark is now 24 instead of 25, the number CI measures.
