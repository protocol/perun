### Fixed
- A review run that broke off on an internal error could exit 0 and look clean. It now prints the finished rows, says
  `SCAN STOPPED` and exits non-zero.
