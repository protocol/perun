### Added

- The weekly card (`/perun:perun`) shows merged pull requests, lead time and gate pass rate, each next to
  the same number of days before. It reads them from GitHub with your own `gh` login, read-only.
- A value that cannot be read shows "unknown" with a short reason. Without GitHub, merged pull requests
  come from git merge commits and show as "at least N", with no comparison.
