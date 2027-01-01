#!/usr/bin/env python3
"""A repeated audit (REVIEW_ROW_KEY=1) keeps one header-not-found row per header with the old text, so an old
state file shows no new finding; without it the headers share one row. Run: python3 scripts/test_header_row_key.py"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(SKILL))
import header_config  # noqa: E402


class HeaderRowKey(unittest.TestCase):
    def rows(self, **extra):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "vercel.json").write_text("{}\n")
            env = {k: v for k, v in os.environ.items() if k != "REVIEW_ROW_KEY"}
            p = subprocess.run([sys.executable, "-I", str(SKILL / "header_config.py"), t], capture_output=True,
                               text=True, env={**env, **extra}, check=True)
        return [line.split("\t")[3] for line in p.stdout.splitlines() if "header-not-found" in line]

    def test_row_key_keeps_the_old_rows(self):
        want = [header_config.NOT_FOUND % h for h in (*header_config.SECURITY_HEADERS, "x-frame-options")]
        self.assertEqual(self.rows(REVIEW_ROW_KEY="1"), sorted(want))

    def test_without_it_one_row(self):
        self.assertEqual(len(self.rows()), 1)


if __name__ == "__main__":
    unittest.main()
