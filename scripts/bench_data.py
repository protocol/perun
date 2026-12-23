"""Skip guard for checks that read raw benchmark runs.

The raw runs under docs/bench are not in the tree (only the summaries and inputs are). They are
unchanged at the tag named in TAG, and scripts/fetch-bench.sh restores them.
"""
import os
import sys
from pathlib import Path

TAG = "v1.697.0"
ROOT = Path(__file__).resolve().parent.parent


def need(rel: str, root: Path = ROOT) -> None:
    """Return when the raw run file `rel` (repository-relative) exists under `root`.

    Otherwise print one line with the fetch command and end the process: `SKIP`, exit 0, as other optional
    steps do; `FAIL`, exit 1, when REQUIRE_BENCH=1 (CI, where missing data must not pass).
    """
    if (root / rel).exists():
        return
    required = os.environ.get("REQUIRE_BENCH") == "1"
    print(f"{'FAIL' if required else 'SKIP'}: raw benchmark runs are not in this checkout; "
          f"fetch them from tag {TAG} with: bash scripts/fetch-bench.sh")
    sys.exit(1 if required else 0)
