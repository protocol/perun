### Changed

- `stage_run.py` prints `stage_run: stage NAME: queued Ns (REASON)` to stderr every `PERUN_QUEUE_NOTE_SECS` seconds (default 120, read from the one definition in `serial_gate.py`) while it waits for a heavy slot or the train gate; the DEFER lines and exit codes are unchanged.
- A wait of at least 1 s that ends (acquired or deferred) in `stage_run.py`, `serial_gate.py` and `job_lease.py` appends one `{"lock","waited_s","outcome","at"}` line to `PERUN_WAIT_LEDGER`, else `<git-common-dir>/lock-wait.jsonl` (one writer, `train_yield.record_wait`; a failed append never fails or delays the job). `scrub_env.sh` points it into its throwaway dir so test runs never reach the real ledger.
- `train_yield.py report` prints three more lines after its existing ones: train wall time p50, the share of trains that ended on their own wall-clock budget, and the lock-wait count, p50 and max. A counted wait is a run the lease kept from colliding; a run that bypasses the lease is not counted.
- `train_land.sh` records outcome `timeout` for a train that ends on its own wall-clock budget (exit 5 from `tick`); it counts as a ride exactly like outcome `""`.

Closes the two items #1574 still listed.
