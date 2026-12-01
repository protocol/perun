### Changed

- Every doc the README links now opens with a prose paragraph of 50 words or fewer that says what the page tells the reader: capability-matrix, review-cost-per-recall, for-leaders, host-safety, getting-started and technical-overview were split, perun-vs-rivals opens with its bottom line. Text was moved and folded only.
- `docs/perun-vs-rivals.md`: bottom line first, a short "Jump to" list, the harness paragraph moved below the first table.
- `docs/host-safety.md`: the 6-column host table is two narrower tables (sandbox facts and what you must set, then switch, what Perun sets and residual risk).
- `docs/getting-started.md`: auto-update internals, cooldown, unreachable installs and one copy per install sit in one `<details>` block; "Update now" and Remove stay visible; the skill catalog table is replaced by a link to README's "What you get".
- README: one flowchart of what happens in a review.
- `scripts/test_readme_front_door.py` fails when a README-linked doc (generated ones exempt) lacks a 1-50 word prose opener.

size-budget-raise: README.md 8953→9327 one review flowchart
