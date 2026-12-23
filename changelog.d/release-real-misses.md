### Added

- When a release fixes a problem that Perun missed in real use and that has a public issue, its release text starts with that fix. CI shows that the fix's test fails on the previous release and passes now. The list of such fixes is `docs/real-misses.tsv`.
- When a skill changed since the previous release, the release text says that the test on hidden cases was not run for this version.
- The pull request that updates a project's copy of Perun links to the releases page.
- The bug report form asks for a made-up example when Perun missed a problem.
