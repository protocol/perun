### Fixed
- The spend reports now price `claude-opus-5-6`, `claude-sonnet-5-6` and `claude-fable-5-2`; before, their tokens showed as UNPRICED and added nothing to the dollar figure. The built-in rates are dated 2026-12-24; every other row was checked against the price page that day and is unchanged.
- A session, rollup or spend hub report with a model that has no rate row now says once how to price it: the address of the price page and `--rates`.
