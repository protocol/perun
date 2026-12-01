#!/usr/bin/env python3
"""Lint + tests: no paginated `gh` call aggregates inside --jq.

`gh api --paginate --jq EXPR` runs EXPR once per page, so an aggregate (last, length, sort_by, ...) prints one
answer per page and a reader taking the first line gets page 1's answer. Use `--paginate --slurp URL | jq 'add | ...'`
or ask the API for the newest N. `paginated_aggregates(text)` returns (line, expr) for each offending call.
"""
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGG = ("last first length add sort sort_by max max_by min min_by unique unique_by group_by reverse").split()
# A builtin is a bare word: not after a dot or word char, not a `key:` in an object literal.
AGG_RE = re.compile(r"(?<![\w.$])(?:%s)\b(?![\w-]|\s*:)|\.\[-" % "|".join(AGG))
JQ_RE = re.compile(r"""(?<![\w-])(?:--jq|-q)"?(?:=|\s+|\s*,\s*)('[^']*'|"(?:[^"\\]|\\.)*"|[^\s'"|;)\]]+)""")
STR_RE = re.compile(r'"(?:[^"\\]|\\.)*"')


def paginated_aggregates(text):
    """Return [(line_no, expr)] for each --paginate call whose --jq/-q expression holds an aggregate builtin.

    A call is one line plus its continuations (trailing backslash, or a line ending in , ( [); a blank line ends it.
    Edge cases: `.last_seen` is a field, string literals are ignored, --jq without --paginate is fine.
    """
    lines = text.splitlines()
    hits, i = [], 0
    while i < len(lines):
        j = i
        while j + 1 < len(lines) and lines[j].rstrip().endswith(("\\", ",", "(", "[")) and lines[j + 1].strip():
            j += 1
        chunk = "\n".join(lines[i:j + 1])
        if "--paginate" in chunk:
            for m in JQ_RE.finditer(chunk):
                expr = m.group(1)[1:-1] if m.group(1)[0] in "'\"" else m.group(1)
                if AGG_RE.search(STR_RE.sub('""', expr)):
                    hits.append((i + 1 + chunk[:m.start()].count("\n"), expr))
        i = j + 1
    return hits


def repo_hits():
    out = []
    for top in (".claude/skills", "scripts"):
        for dp, dn, fn in os.walk(ROOT / top):
            dn[:] = [d for d in dn if d not in ("__pycache__", ".git")]
            for f in fn:
                p = Path(dp) / f
                if p.resolve() == Path(__file__).resolve():
                    continue
                try:
                    text = p.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                out += ["%s:%d: %s" % (p.relative_to(ROOT), n, e) for n, e in paginated_aggregates(text)]
    return out


class Cases(unittest.TestCase):
    def flagged(self, s):
        return bool(paginated_aggregates(s))

    def test_flagged(self):
        for s in ("gh api --paginate X --jq 'last'",
                  "gh api X --paginate -q '.[-1:][] | .created_at'",
                  "gh api --paginate X --jq length",
                  "gh api --paginate X --jq=length",
                  'cmd = ["gh", "api", "--paginate", URL,\n       "--jq", "sort_by(.n)"]',
                  "gh api --paginate X \\\n  --jq 'max_by(.n)'"):
            self.assertTrue(self.flagged(s), s)

    def test_clean(self):
        for s in ("gh api --paginate X --jq '.[] | .id'",
                  "gh api --paginate --slurp X | jq 'add | last'",
                  "gh api --paginate X --jq '.[] | select(.last_seen)'",
                  "gh api --paginate X --jq '.[] | {last: .a, n: .length}'",
                  "gh api --paginate X --jq '.[] | select(.k == \"first\")'",
                  "gh api X --jq 'last'",
                  "gh api --paginate X\n\ngh api Y --jq 'last'"):
            self.assertFalse(self.flagged(s), s)

    def test_repo_clean(self):
        self.assertEqual(repo_hits(), [])


if __name__ == "__main__":
    unittest.main()
