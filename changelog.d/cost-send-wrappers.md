### Added

- `cost_limit_map.py` now lists `send...Email` and `send...Sms` calls, bot `sendMessage` calls and NestJS file interceptors without a `fileSize` limit.

### Fixed

- `tenant_scope_check.py` reads typed calls (`findMany<Row>(`, `delete<Row>(`), so typed calls by id are now reported as well, leaves `seeders` and `cron` folders outside `app/api` out of the list checks, and says that an unfiltered list reads every tenant's rows unless the client is scoped.
