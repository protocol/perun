#!/usr/bin/env python3
"""The help of org_audit_driver.py --noise-re says what review_checks.sh skips: code scanners only, one row per folder."""
import subprocess
import sys
import unittest
from pathlib import Path

DRIVER = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/org_audit_driver.py"


class NoiseHelp(unittest.TestCase):
    def test_help_text(self):
        out = subprocess.run([sys.executable, "-I", str(DRIVER), "--help"], capture_output=True, text=True, check=True).stdout
        text = " ".join(out.split())
        self.assertIn("each skipped folder is a NOT CHECKED row", text)
        self.assertNotIn("jq check", text)


if __name__ == "__main__":
    unittest.main()
