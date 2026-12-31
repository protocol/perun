#!/usr/bin/env python3
"""Tests: both decision_gate messages ask for a new record file and for reading an earlier ruling first."""
import contextlib
import io
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-delivery/scripts"))
import decision_gate as dg  # noqa: E402


class EarlierRulings(unittest.TestCase):
    def test_stop_message(self):
        m = dg.STOP_MSG.format(m=1, d="D/decision.md", q="D")
        self.assertIn("create D/decision.md (any .md name: use a new <subject>.md each time so earlier rulings stay; "
                      "first `ls -t D | head` and read one on this subject)", m)

    def test_stop_command_quotes_a_path_with_a_space(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = os.path.join(tmp, "my project", "decisions")
            err = io.StringIO()
            with mock.patch.dict(os.environ, {"PERUN_DECISION_DIR": d}), contextlib.redirect_stderr(err):
                self.assertEqual(dg.stop({"last_assistant_message": "Should I ship it?"}), 2)
            command = err.getvalue().split("first `")[1].split("`")[0]
            self.assertEqual(shlex.split(command), ["ls", "-t", d, "|", "head"])

    def test_block_message(self):
        self.assertIn("(any .md name; the Write tool makes the dir; use a new <subject>.md each time so earlier rulings "
                      "stay, and first read an earlier one on this subject)", dg.block_message())


if __name__ == "__main__":
    unittest.main()
