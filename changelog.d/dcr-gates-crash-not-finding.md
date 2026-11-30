### Fixed

- `dcr-gates.sh` no longer reports a crashing gate script (uncaught exception, SyntaxError, or a crashing selftest, such as on an older interpreter) as `<gate> FAIL` or `selftest FAILED`: Python exits 1 on a crash, the same code as a finding. A non-zero exit whose stderr has a traceback or a SyntaxError line now prints `COULD NOT CHECK` and still fails the run (fail closed). Tests in `scripts/test-dcr-gates-crash.sh`.
- `scripts/test_python39_compat.py` fails on a shipped skill script that Python 3.9 cannot run (a 3.10-only syntax, `zip(strict=)`, or an `X | Y` annotation without `from __future__ import annotations`); six scripts that had such annotations now import it.
