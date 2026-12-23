### Fixed

- `bench_check.py --changed` now reads every `SHA256*frozen*.txt` under `docs/bench`: deleting or renaming a file that any of them names fails, and so does editing it when it sits under `docs/bench`. Such a list can no longer be deleted, renamed or edited either. Before, only the changed bench's own folder was checked, so a cleanup could delete files that another bench had frozen and the check stayed green.
