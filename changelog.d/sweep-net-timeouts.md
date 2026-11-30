### Fixed

- `audit_sweep.py` and `org_leak_sweep.py` no longer hang on a stalled network call. An `--org` clone is bounded at 600 s (`CLONE_TIMEOUT`) and git never prompts on the terminal, so a stalled remote becomes that repo's `ERROR` row ("clone timed out"), exit 1, state untouched; the hub run in `audit_sweep.py` has a 6 h wall backstop (`SCAN_TIMEOUT`, "scanner timed out"); the org listing in `org_leak_sweep.py` stops after 60 s per page. The shared `run()` keeps no default timeout, because scans run long.
