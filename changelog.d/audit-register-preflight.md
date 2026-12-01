### Added

- `findings_register_check.py` checks a findings-register TSV: it flags a due date that differs from the first detection date plus the severity window (example windows critical 7, high 30, medium 60, low 90 days, overridable with `--window`) and rows that share a fingerprint, naming the earliest row to fold into, whose detection date and recorded severity stand (#2521).

- `findings_register_check.py` hardening: every malformed input (short row, empty or non-UTF-8 file, directory path, bad date, out-of-range date, bad or duplicate `--window` value) exits 2 with empty stdout; a clean run prints nothing (#2521).
