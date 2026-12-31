#!/usr/bin/env python3
"""Tests: the approvals refusal of bypass_guard prints its own message, not the git hook one."""
import contextlib
import io
import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-delivery/scripts"))
import bypass_guard as bg  # noqa: E402


def run(cmd):
    """Feed `cmd` to the hook as input text (nothing is executed); return (exit code, stderr)."""
    old, err = sys.stdin, io.StringIO()
    sys.stdin = io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}))
    try:
        with contextlib.redirect_stderr(err):
            return bg.main(), err.getvalue()
    finally:
        sys.stdin = old


class Message(unittest.TestCase):
    def test_approvals_message(self):
        code, err = run("touch .perun/approvals/x")
        self.assertEqual(code, 2)
        self.assertEqual(err, 'Blocked: line 1 of this command names "approvals" (.perun/approvals/x). .perun/approvals holds gate overrides: '
                              'only a verified human writes there, never a lane. Nor does a lane switch off another tool\'s approvals. If the word stands only in a comment or a text there, leave it out. '
                              'The project\'s own approvals pass when the command does not say "perun".\n')

    def test_it_names_the_line_and_the_word(self):
        for cmd, where in (("mkdir a\n# wait for .perun/Approvals: two\nmkdir b", "line 2 of this command names \"approvals\" (.perun/Approvals:)"),
                           ("echo 'unterminated .perun/approvals", "line 1 of this command names \"approvals\" (.perun/approvals)"),
                           ("git add src/approvals/a.ts\ntouch .perun/approvals/x", "line 2 of this command names \"approvals\" (.perun/approvals/x)"),
                           ("eval touch .perun/appro''vals/x", "line ? of this command names \"approvals\" (approvals)"),
                           ("touch {0} .perun/approvals/{1}", "(.perun/approvals/{1})")):
            code, err = run(cmd)
            self.assertEqual((code, where in err), (2, True), (cmd, err))

    def test_hook_bypass_message_unchanged(self):
        code, err = run("git commit --no-verify -m x")
        self.assertEqual(code, 2)
        self.assertIn("Blocked git hook bypass (--no-verify)", err)

    def test_a_long_text_without_a_space_takes_no_time(self):
        start = time.perf_counter()
        code, err = run("echo '" + "x1," * 20_000 + "' > .perun/approvals/x")
        self.assertEqual((code, "(.perun/approvals/x)" in err), (2, True))
        self.assertLess(time.perf_counter() - start, 5)


if __name__ == "__main__":
    unittest.main()
