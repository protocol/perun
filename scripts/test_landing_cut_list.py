#!/usr/bin/env python3
"""Regression: a PR list as long as the call's limit is cut, so landing_watchdog must say "at least N"."""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_landing_watchdog import GREEN, Base, lw  # noqa: E402


class Cut(Base):
    def line(self, n):
        self.set_prs([GREEN] * n)
        return lw.hook({"hook_event_name": "UserPromptSubmit", "cwd": str(self.repo)}, now=time.time() + n * 3600)

    def test_full_page_says_at_least(self):
        self.assertIn("at least 100 green PRs waiting", self.line(100))

    def test_short_page_says_the_count(self):
        out = self.line(99)
        self.assertIn("99 green PRs waiting", out)
        self.assertNotIn("at least", out)

    def test_ready_age_line_says_at_least(self):
        probe = lw.probe(str(self.repo), 30)
        self.assertIn("at least 3 green PRs waiting", lw._age([9.0] * 3, (1, 1), lw._Cut(3)))
        self.assertEqual(len(probe), 8)


if __name__ == "__main__":
    unittest.main()
