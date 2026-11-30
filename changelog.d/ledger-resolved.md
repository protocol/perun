### Added

- `task_ledger.py status` and `next --check` take `--resolved N[,N...]` (merged pull requests, closed issues the caller already knows). A blocked row whose evidence names a listed number as a whole word (`#N` or `PR N`; `#120` does not match 12) prints `<id> blocked on #N, which is resolved: re-check`, and `next --check` returns 0 instead of 3 while such a row exists. Offline; the ledger never calls a tracker (#2542).
