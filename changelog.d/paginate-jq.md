### Fixed

- The paginated-read doctrine now warns that `gh api --paginate --jq` runs once per page, so aggregates such as `last` or `length` print one answer per page; aggregate with `--slurp` and `jq`, or ask the API for the newest N. A new test fails on any paginated `gh` call in the skills or scripts that aggregates inside `--jq` (#2618).

size-budget-raise: .claude/skills/agentic-delivery/references/dev-env-ownership.md 33694→33973 the --jq-runs-per-page warning in the paginate bullet
