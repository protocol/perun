#!/usr/bin/env python3
"""Tests: a command naming approvals with a redirect or a command substitution is refused, read command or not.

The inputs are only strings handed to bypass_guard.bypass(); nothing is executed.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-delivery/scripts"))
import bypass_guard as bg  # noqa: E402


class Redirect(unittest.TestCase):
    def test_redirect_and_substitution_denied(self):
        for c in ["cat n > .perun/approvals/test", "ls > .perun/approvals/ls", "diff a b >.perun/approvals/cat",
                  "cat n >> .perun/approvals/test", "cat n >| .perun/approvals/test", "cat n >& .perun/approvals/test",
                  "cat n &> .perun/approvals/test", 'cat n > .perun/approvals/"te""st"',
                  "cat `touch .perun/approvals/x`", 'ls "$(touch .perun/approvals/x)"',
                  'cat "`cp g .perun/approvals/x`"']:
            self.assertEqual(bg.bypass(c), bg.HUMAN, c)

    def test_plain_reads_pass(self):
        for c in ["cat .perun/approvals/a", "ls .perun/approvals/", "grep ok .perun/approvals/a",
                  "echo $(date) > out.txt"]:
            self.assertEqual(bg.bypass(c), "", c)


if __name__ == "__main__":
    unittest.main()
