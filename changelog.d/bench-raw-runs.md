### Changed

- The raw benchmark runs under `docs/bench` are no longer in the tree (about 86,000 files), so clones and installs are much smaller. Summaries, inputs (all those frozen by landed benches) and the runs behind the scoreboard and published numbers stay. Everything is unchanged at tag `v1.697.0`; `bash scripts/fetch-bench.sh` restores it. History is not rewritten (#2531).
- Checks that recompute recorded results from raw runs print one `SKIP` line without them; CI restores the runs first and fails if they are missing (`REQUIRE_BENCH=1`). The evil-twin recorded runs stay in the tree, so a plain clone never repeats those model calls. The `docs/bench` size ratchet baseline is lowered to the new size.
