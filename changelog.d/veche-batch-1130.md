### Fixed

- Veche prints `check before acting: ...` on stderr and fills `check_before_acting` with the change conditions its seats tag `checkable_now`, plus a one-line `twin dissent: ...`; the caller protocol is in `council.md`.
- Veche estimates a run's characters before the first call and stops at 0 calls when the estimate exceeds `--max-chars`, naming the packet size, the estimate and a `--max-chars` value that fits.
- A seat's REVISE or HOLD whose objection names a retained check that already catches it, with no reason it misses, is demoted to PASS_TO_USER and recorded under `notes`.
- Veche refuses an `--option` that is a synonym of the built-in `do-nothing` baseline (`keep`, `no-change`, `status-quo`, `none`, `nothing`, `wait`, any case).
- Veche closers: `flag` and `go-if-...` are reserved decision values (option names rejected, malformed `go-if-x` rejected by the validator); a measurable kill criterion needs a number, ISO date, window word or -ly form once numbered labels (`Phase 2`, `step 3`, `v2`, `#12`) are dropped; `run()` tolerates a Namespace without `twin_cmd`; `--due` exits 2 when combined with other flags; empty outcomes count as none and `review_date` must be `YYYY-MM-DD`.

size-budget-raise: .claude/skills/idea-critic/references/council.md 10832→11439 caller check-before-acting row and the measurable-tripwire wording
