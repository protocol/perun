### Added

- `lint_ui_slop.py` gains `emoji-icon`, `transition-all` and `live-figure` rules and flags CSS `scroll-behavior: smooth`, JS `behavior: 'smooth'` and `.animate(` under `no-reduced-motion` when the file has no reduced-motion mention. `--hook` keeps reporting only the earlier rules until precision on real repos is measured.

### Changed

- The capability matrix impeccable row now states what ships: model-free rules in `lint_ui_slop.py`, run by review domain P or an opt-in hook, not called by `review_checks.sh`, precision on real repos not yet measured.
