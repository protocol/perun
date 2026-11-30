### Added
- `.perun/scorecard.json`: a per-repo scorecard of measured rows (value, commit, date, floor, target, direction) with six rows for this repo, each backed by a free offline instrument.
- `coverage_ledger.py --scorecard FILE [--base REF]`: validates the scorecard (schema, staleness against HEAD, floors past their limit) and ratchets floors so a floor can only loosen with a new dated `floor_change`. CI runs it next to the size-budget ratchet.

### Changed
- The non-coder summary in `report-format.md` now shows a measured view (PASS, below target, FAIL, UNMEASURED per area, the worst one sets the verdict) instead of a judged seven-area traffic-light table. The one-line verdict keeps its three status words, now derived from those states. The example report and leader docs follow.
