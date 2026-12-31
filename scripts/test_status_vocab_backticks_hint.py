#!/usr/bin/env python3
"""Both lints that flag a status word say that the name of a column or label goes in backticks. Fictional text."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/communication-structure/scripts"
HINT = "; the name of a column or label, not a claim, goes in backticks"


class Hint(unittest.TestCase):
    def test_both_messages(self):
        sys.path.insert(0, str(SCRIPTS))
        import comms_lint
        with tempfile.TemporaryDirectory() as t:
            p = Path(t, "s.md")
            p.write_text("The Acme export is live.\n")
            out = subprocess.run([sys.executable, str(SCRIPTS / "status_vocab_lint.py"), "--file", str(p)], capture_output=True, text=True).stdout
        self.assertIn(HINT + "\n", out)
        res = comms_lint.lint("status", "The Acme export is live.\n")
        self.assertIn(HINT, comms_lint.render(res))


if __name__ == "__main__":
    unittest.main()
