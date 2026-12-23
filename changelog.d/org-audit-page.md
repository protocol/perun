### Added

- `org_audit_driver.py` writes `PAGE.md` over all audited repositories: how many were checked fully, partly, cut off by the time limit or not at all, findings by severity with "no rating" counted apart, critical and high findings by place, and what was not checked. `--page` renders the page again without a scan.
- A scanner that is not installed now also appears as a `not-checked` row in the repository's JSON file of a batch audit.

### Fixed

- A batch audit of a repository that is stopped by `--timeout` keeps the gitleaks, osv-scanner and trivy findings it already had; they were dropped before.
- A path that contains the words of a skip line no longer makes `review_checks.sh` report a check as skipped and drop its findings.
