### Fixed
- The audit report check no longer refuses five kinds of correct lines: a sink call it does not know, when the finding names the call in backticks; `morgan`, `pino`, `winston` and access logs; a web address such as `/my/profile.json`; a NOT RUN name with blanks or slashes; and "No vulnerability scan ran". A safety claim or citation in a paragraph is now reported on its own line.

### Added
- `report_contract_lint.py --fix`: a failing `--done` keeps the draft, and `<line number>: <new text>` lines correct it, so the whole report is not typed again.
