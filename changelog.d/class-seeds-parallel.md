### Changed

- `scripts/test_class_seeds.py` runs its cases concurrently in threads (`SEED_JOBS`, default the CPU count; `SEED_JOBS=1` is the serial run) and prints in case order, with every `hub:` case in one worker because the hub's heavy lease and tool caches are machine-wide. The real-hub CI job timeout goes from 35 to 45 minutes.
