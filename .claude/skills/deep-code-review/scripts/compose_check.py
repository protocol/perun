#!/usr/bin/env python3
"""compose_check.py N < merged.md: check a composed review list keeps every /code-review finding.

Purpose: the DIFF compose step numbers the `code-review` skill's findings CR1..CRN and must never drop or merge one away.
Reads the merged list on stdin; index i is kept only on a line holding a `CR<i>` token and CONFIRMED or UNCONFIRMED, so a
prose mention ("dup of CR2") does not count. Exit 0 when all of 1..N are kept (N=0 is valid: nothing to keep), 1 when any
is missing (printed to stderr), 2 on bad usage (N not a non-negative ASCII integer).
Edge cases: indices beyond N are ignored; `CR1` does not match inside `CR10` or a longer word; unicode digits are rejected.
Side effects: none.
"""
import re
import sys

TOKEN = re.compile(r"(?<![A-Za-z0-9])CR(\d+)(?![A-Za-z0-9])", re.ASCII)


def missing(text, n):
    """Return the indices in 1..n with no labelled `CR<i>` line in text."""
    seen = {int(m) for ln in text.splitlines() if "CONFIRMED" in ln for m in TOKEN.findall(ln)}
    return [i for i in range(1, n + 1) if i not in seen]


def main(argv):
    if len(argv) != 2 or not re.fullmatch(r"0|[1-9][0-9]*", argv[1], re.ASCII):
        print("usage: compose_check.py N < merged.md", file=sys.stderr)
        return 2
    gone = missing(sys.stdin.read(), int(argv[1]))
    if gone:
        print("compose: dropped CR" + ", CR".join(map(str, gone)), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
