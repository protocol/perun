#!/usr/bin/env python3
"""The council page lets three helpers run the project's own code. A copy protects files only, so the limits on everything else must stand in the brief: the helpers get nothing but that."""
import re
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parent.parent / ".claude/skills/idea-critic/references/in-session.md").read_text(encoding="utf-8")


class CopyLimits(unittest.TestCase):
    def test_the_brief_says_what_a_copy_does_not_protect(self):
        line = next(x for x in re.search(r"(?s)```text\n(.*?)```", PAGE)[1].splitlines() if "<separate copy>" in x)
        for limit in ("no network", "installs", "shared database", "real sign-ins"):
            self.assertIn(limit, line)

    def test_the_copy_leaves_out_the_sign_ins(self):
        self.assertIn("a separate copy (fresh clone, no `.env`; never what deletes, sends or deploys)", " ".join(PAGE.split()))


if __name__ == "__main__":
    unittest.main()
