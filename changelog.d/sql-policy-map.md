### Added

- `review_checks.sh --full` now reads SQL files for Postgres row policies and `SECURITY DEFINER` functions (`scripts/sql_policy_map.py`, rows of the tool `sql-policy`, all leads): a policy that lets everyone update or delete (`open-write-policy`), a policy that lets anonymous users insert anything (`anon-insert-policy`), and a definer function or procedure that runs SQL text made from a parameter (`definer-dynamic-sql`).
- Each policy and function is judged on its last state in migration order. A repository with no SQL file is `SKIPPED`; a file that was not read is a `not-checked` row.
