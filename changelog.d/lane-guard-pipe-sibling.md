### Fixed

- `lane_guard.py` no longer blames a "previous agent" when the flagged process is the guard's own pipe sibling (for example `| tail`) or `&` job. It still refuses, but names the same shell command and says to run the guard alone on its line. `lane_liveness.py` now reads each process's parent from lsof's R field. The lane preamble says the guard runs alone on its line.
