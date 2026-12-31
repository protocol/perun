#!/usr/bin/env python3
"""Tests: the README top and the guide's "Update now" steps tell a plugin user how updates reach them."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "claude plugin update perun@perun"


class UpdateNote(unittest.TestCase):
    def check(self, text):
        self.assertIn(COMMAND, text)
        self.assertRegex(" ".join(text.split()), r"(?i)turn (it |auto-update )?on\b")

    def test_readme_before_the_first_section(self):
        self.check((ROOT / "README.md").read_text(encoding="utf-8").split("\n## ")[0])

    def test_guide_update_now_steps(self):
        guide = (ROOT / "docs/getting-started.md").read_text(encoding="utf-8")
        self.check(re.search(r"\*\*Update now\.\*\*.*?<details>", guide, re.S)[0])


if __name__ == "__main__":
    unittest.main()
