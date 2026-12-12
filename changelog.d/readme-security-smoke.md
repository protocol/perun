### Changed
- The README's opening paragraph now records a 3-case security-advisory smoke (2026-12-12): strict hits `/code-review` 2, Perun 1, `/security-review` 1, Perun at 1.88x the cost of `/code-review`, notes the runs were single-run and anecdotal, and that the 20-case main run was not started. It also adds the native-path cost (1.52x, 1 missed reference bug) and qualifies the "not benchmarked" line for domain checklists. The README byte budget rises with it.
- size-budget-raise: README.md 9372→9726 3-case security smoke recorded in the opening paragraph
