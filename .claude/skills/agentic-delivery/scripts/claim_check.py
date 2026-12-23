#!/usr/bin/env python3
"""Re-measure a patch's claimed count: claim_check.py --claimed N -- CMD [ARGS...].

Runs CMD, takes the last integer in its stdout as the measured value and compares it with N. A difference prints
`claimed N, measured M` and exits 1; a match prints the same line and exits 0. A command that fails, or prints no
integer, or is missing or not executable, exits 2 (cannot check, never a pass). Side effects: whatever CMD does; run it read-only.
"""
import argparse
import re
import subprocess
import sys


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--claimed", type=int, required=True)
    ap.add_argument("cmd", nargs="+")
    a = ap.parse_args(argv)
    try:
        p = subprocess.run(a.cmd, capture_output=True, text=True)
    except OSError as e:
        print(f"cannot measure: {e.strerror or e}")
        return 2
    nums = re.findall(r"-?\d+", p.stdout)
    if p.returncode or not nums:
        print(f"cannot measure: rc={p.returncode}" if p.returncode else "cannot measure: no integer in stdout")
        return 2
    m = int(nums[-1])
    print(f"claimed {a.claimed}, measured {m}")
    return 0 if m == a.claimed else 1


if __name__ == "__main__":
    sys.exit(main())
