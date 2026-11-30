### Fixed
- `coverage_ledger.py --scorecard --base`: a loosened floor now needs a `floor_change` dated after the base row's date (changed text with the same date no longer passes).
- A loosened `target` (direction-aware) is gated the same way as a floor.
- A scorecard row present at base but deleted at head now fails unless a `changelog.d` fragment carries a `scorecard-row-drop:` line with the row id and a reason; `ci-gates.sh fragments` validates that line's shape.
- The `wired-standards-classes` scorecard row is re-measured at this head (13, was 9).
