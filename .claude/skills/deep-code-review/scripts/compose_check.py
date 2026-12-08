#!/usr/bin/env python3
"""compose_check.py N < merged.md: check a composed review list keeps every /code-review finding.

Purpose: the DIFF compose step numbers the `code-review` skill's findings CR1..CRN and must never drop or merge one away.
Reads the merged list on stdin; index i is kept only on a line that STARTS with `CR<i>` (after an optional `>` or `|`, list
marker, bold or backticks) followed by the whole word CONFIRMED or UNCONFIRMED (separator: space, `:`, `|` or a dash) and
later a `file:line` token, e.g. `- **CR2** CONFIRMED High a.py:3 ...` or `| CR4 | CONFIRMED | High | a.py:3 |`. Only the
leading index counts; a header, a prose mention ("dup of CR2"), `CONFIRMED: CR1 CR2` or a line with no file:line credits
nothing. Exit 0 when all of 1..N are kept (N=0 is valid: nothing to keep), 1 when any
is missing (printed to stderr), 2 on bad usage (N not a non-negative ASCII integer).
Edge cases: indices beyond N are ignored; `CR1` does not match inside `CR10` or a longer word; unicode digits are rejected.
Side effects: none.
"""
import re
import sys

# finding line: [>|] [list marker] [bold|`] CR<i> [bold|`] [sep] CONFIRMED|UNCONFIRMED ... file:line
LINE = re.compile(r"\s*(?:[>|]\s*)?(?:[-*+]\s+|\d+[.)]\s+)?(?:\*\*|__|`)?CR(\d+):?(?:\*\*|__|`)?[\s:|–—-]+(?:\*\*|__)?(?:UNCONFIRMED|CONFIRMED)\b.*?\s\S+:\d+")


def missing(text, n):
    """Return the indices in 1..n with no finding line `CR<i> CONFIRMED|UNCONFIRMED ... file:line` in text."""
    seen = set()
    for ln in text.splitlines():
        m = LINE.match(ln)
        if m:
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
