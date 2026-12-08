#!/usr/bin/env python3
"""compose_check.py N < merged.md: check a composed review list keeps every /code-review finding.

Purpose: the DIFF compose step numbers the `code-review` skill's findings CR1..CRN and must never drop or merge one away.
Reads the merged list on stdin; index i is kept only on a finding line that STARTS with `CR<i>` (after an optional list
marker or bold) followed by the whole word CONFIRMED or UNCONFIRMED, e.g. `- **CR2** CONFIRMED High a.py:3 ...`. Only the
leading index counts; a line naming that index twice, a header, a prose mention ("dup of CR2") or `CONFIRMED: CR1 CR2` credits
nothing. Exit 0 when all of 1..N are kept (N=0 is valid: nothing to keep), 1 when any
is missing (printed to stderr), 2 on bad usage (N not a non-negative ASCII integer).
Edge cases: indices beyond N are ignored; `CR1` does not match inside `CR10` or a longer word; unicode digits are rejected.
Side effects: none.
"""
import re
import sys

TOKEN = re.compile(r"(?<![A-Za-z0-9])CR(\d+)(?![A-Za-z0-9])", re.ASCII)
# finding line: [list marker] [bold] CR<i> [bold] [:] CONFIRMED|UNCONFIRMED <severity> file:line ...
LINE = re.compile(r"\s*(?:[-*+]\s+|\d+[.)]\s+)?(?:\*\*|__)?CR(\d+)(?:\*\*|__)?:?\s+(?:\*\*|__)?(?:UNCONFIRMED|CONFIRMED)\b", re.ASCII)


def missing(text, n):
    """Return the indices in 1..n with no finding line `CR<i> CONFIRMED|UNCONFIRMED ...` in text."""
    seen = set()
    for ln in text.splitlines():
        m = LINE.match(ln)
        if m and TOKEN.findall(ln).count(m.group(1)) == 1:
            seen.add(int(m.group(1)))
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
