### Changed

- The auto-update cache clone no longer checks out `docs/bench` (raw bench runs: 91,737 files, 143,866,299 bytes tracked; 420,496 KB of a 556,088 KB cache clone, du -sk on a real install). `perun_auto_update.py` enables a classic non-cone sparse checkout (`core.sparseCheckout=true`, `core.sparseCheckoutCone=false`, patterns `/*` and `!/docs/bench/` in the clone's `info/sparse-checkout`) before every checkout, on fresh and existing caches, with no `git sparse-checkout` subcommand and no blob filter so older gits and proxies keep working (Refs #2531).
- New CI test `scripts/ci-tests.d/bench-payload.sh` fails when `docs/bench` grows more than 10% past the recorded base in files or bytes, or when `SHA256SUMS` lists a `docs/bench/` path (Refs #2531).
