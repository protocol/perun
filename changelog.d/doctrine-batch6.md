### Added

Three gates and one clause that close the remaining asks of #2576 (ask 3), #2545 and #2535, each with a seeded eval and a fixture test.

- `rate_window_check.py REVIEW.md` refuses a scored rate whose read does not start at the `Window-start:` named in the review header; a date-only read passes only on the window start's date with extra-hours stated (#2576). Eval: `rate-score-window-start-gate`.
- `measure_preflight.py --check-rows FILE` exits 1 naming each `measurement:` row with neither `preflight: PASS` nor the exact scope-limit line (#2545). Eval: `audit-row-scope-limit-gate`.
- verification-handback.md names `claim_probe.py` as the duplicate check that runs before work (#2535 kill criterion); eval `doc-patch-numbers-against-source` covers step 4.

Still open: #2535 Measure (share of patches changed or dropped by review, per wave) is not added because no per-wave review report script exists to extend.

size-budget-raise: .claude/skills/agentic-delivery/references/verification-handback.md 64645→64755 one claim_probe.py clause
size-budget-raise: .claude/skills/deep-code-review/references/data-metrics.md 7137→7486 header and score-line format for the rate-window check
size-budget-raise: .claude/skills/deep-code-review/references/parallel-audit.md 42925→43173 audit row format and --check-rows pointer
