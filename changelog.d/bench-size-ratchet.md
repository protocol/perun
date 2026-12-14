### Changed
- CI: new `ci-gates.sh bench-size` gate caps the tracked file count and bytes of `docs/bench/` at the recorded baseline (91,737 files, 143,866,299 bytes in `scripts/bench-budget.tsv`); growth needs a dated acknowledgement row. `docs/team-install.md` documents a sparse checkout that leaves the folder out of marketplace and auto-update clones (refs #2531).
