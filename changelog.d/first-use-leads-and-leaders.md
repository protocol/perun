### Fixed
- The organisation audit runs on Python 3.9, which macOS brings; before, it stopped with a `TypeError` and wrote nothing. It accepts the inventory file of `org_inventory.py` as its repository list.
- The page and the summary of the organisation audit no longer count lint rows of `ruff`, `pyflakes` and `shellcheck` as findings, and a check that is switched off is no longer called failed.
- `route_auth_map.py --all` no longer lists a line of Perun's own script as a route of the project it is installed in.
- The page for leaders shows both main tests, what repository access changed and what has no price or time, and names the first step and the contact near the top. It no longer says that a test covers the whole method.

### Changed
- The organisation audit writes `PAGE-<date>.md` instead of `PAGE.md`, so the page of an earlier month stays. The page and the result files name the scanned commit of each repository.
- The guide names the security audit of a whole repository and how to compare a later run; the report template of that audit starts with commit, date and version.
