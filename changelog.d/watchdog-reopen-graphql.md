### Fixed

- `landing_watchdog.py` now reads an issue's reopen state with one GraphQL call for the last reopen or close event, instead of page 1 of the oldest-first events list. Issues with more than 100 events are no longer judged on stale state. A malformed response fails closed (#2524).
