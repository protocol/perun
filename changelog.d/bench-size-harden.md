### Changed
- CI: `ci-gates.sh bench-size` now fails closed on an empty or non-numeric `files`/`bytes` field, rejects a dated acknowledgement row below the baseline, and takes `--base <ref>` so the baseline row in `scripts/bench-budget.tsv` cannot rise vs the base ref (the per-PR test step passes `BASE_SHA`) (refs #2531).
