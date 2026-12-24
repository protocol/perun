### Fixed
- Findings of the bundled Semgrep rules now show their CWE and severity in the report, and merge with another scanner's row for the same defect when both name the same CWE. Two `unsafe-api-consumption` rules and two INFO leads stay unrated. After such a merge a `# nosec` or `# noqa` comment still does not lower the bundled rule's finding.
- `perun.js.ssrf` no longer reports a request when the URL written in the call starts with a literal scheme and host. A URL that is stored in a variable first is still reported.

### Changed
- Six bundled rules that cannot tell whether a value is attacker-controlled or a real password now report WARNING instead of ERROR: `perun.js.raw-sql-concat`, `perun.py.raw-sql-format`, `perun.go.raw-sql-sprintf`, `perun.js.prototype-pollution`, `perun.js.hardcoded-basic-auth` and `perun.py.hardcoded-basic-auth`.
