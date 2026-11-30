### Added

- `veche.py --delegated`: for a caller whose operator delegated every decision, `PASS_TO_USER` becomes `REVISE` with the same `decision`, and `verdict_basis` names the rewrite. Do not use it for operator-reserved classes (deploys, spend, permission changes). Without the flag nothing changes.

### Fixed

- `veche.py` `dissent` and `what_would_change_it` now quote a seat whose final vote the critique round set from that round's answer, so a record no longer shows a dropped position. Seats that did not move keep their first-round text, prefixed `round 1: ` when a critique round ran. Tests in `scripts/test_veche_delegated_dissent.py`.

size-budget-raise: .claude/skills/idea-critic/references/council.md 10458→10832 veche --delegated and final-round dissent documented
