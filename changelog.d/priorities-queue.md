### Fixed

- The work queue no longer offers work that `PRIORITIES.md` sets aside. An issue number under "Not now" or "Out of scope" is never the next work, and a parked open P0 is listed as `PARKED: #N`.
- The session brief shows the first ranked line of `PRIORITIES.md`, not the first list line.

### Changed

- The decision critic no longer waits for a second yes on a reversible request: it states the conflict, then does the request.
