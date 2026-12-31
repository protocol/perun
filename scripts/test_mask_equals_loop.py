#!/usr/bin/env python3
"""tenant_scope_check.mask() is one compiled pattern. The character loop it replaced stands here as the reference: both give the same text on random strings."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
from tenant_scope_check import mask  # noqa: E402


def loop(s, keep=False):
    o, i, n, q = list(s), 0, len(s), None
    def blank(a, b, text=False):
        if text and keep: return
        for k in range(a, min(b, n)):
            if o[k] != "\n": o[k] = " "
    while i < n:
        c = s[i]
        if q:
            if c == "\n" and q != "`": q = None
            elif c == "\\": blank(i, i + 2, True); i += 2; continue
            elif c == q: q = None
            else: blank(i, i + 1, True)
        elif s.startswith("//", i) and s[i - 1:i] != "\\":
            j = s.find("\n", i); j = n if j < 0 else j; blank(i, j); i = j; continue
        elif s.startswith("/*", i) and s[i - 1:i] != "\\":
            j = s.find("*/", i + 2); j = n if j < 0 else j + 2; blank(i, j); i = j; continue
        elif c in "'\"`": q = c
        i += 1
    return "".join(o)


class MaskEqualsLoop(unittest.TestCase):
    def test_random_strings(self):
        r = random.Random(28)
        for _ in range(20000):
            s = "".join(r.choice("\"'`\\\\//**\n\nab ") for _ in range(r.randint(0, 24)))
            for keep in (False, True):
                self.assertEqual(mask(s, keep), loop(s, keep), "mask(%r, keep=%s)" % (s, keep))


if __name__ == "__main__":
    unittest.main()
