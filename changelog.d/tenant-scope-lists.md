### Added

- `tenant_scope_check.py` now judges list and aggregate calls (`findMany`, `count`, `aggregate`, `groupBy`) on tenant models: no `where` or an empty one is HIGH, a filter without the tenant field is a lead, and calls whose `where` is built elsewhere are counted in one line so they do not read as checked.
- It also scans `src/lib`, `services` and `repositories` folders. Migration, worker, seed and script folders outside `app/api` are left out of the list checks.
