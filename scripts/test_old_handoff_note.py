#!/usr/bin/env python3
"""Tests for handoff_inject.py on an old note: named only after 7 days, and none for a subagent. Stdlib only."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".claude/skills/agentic-delivery/scripts/handoff_inject.py"
DAY = 86400


class OldHandoffNote(unittest.TestCase):
    """Runs the hook as the host does: JSON on stdin, project directory in the environment."""

    def run_hook(self, days, hook_input, body="next: run the tests\n", priorities=""):
        with tempfile.TemporaryDirectory() as d:
            note = Path(d, ".claude", "handoff.md")
            note.parent.mkdir()
            note.write_text(body)
            then = time.time() - days * DAY - 60
            os.utime(note, (then, then))
            if priorities:
                Path(d, "PRIORITIES.md").write_text(priorities)
            r = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(hook_input), capture_output=True,
                               text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": d}, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout

    def test_compact_and_clear_only_name_a_note_older_than_seven_days(self):
        for source in ("compact", "clear"):
            self.assertEqual(self.run_hook(8, {"source": source}),
                             "Old handoff note not shown (8 days old): .claude/handoff.md\n")

    def test_note_up_to_seven_days_is_printed_as_stale(self):
        out = self.run_hook(6, {"source": "compact"})
        self.assertTrue(out.startswith("STALE:"))
        self.assertIn("next: run the tests", out)

    def test_empty_old_note_and_startup_stay_silent(self):
        self.assertEqual(self.run_hook(8, {"source": "compact"}, body=" \n"), "")
        self.assertEqual(self.run_hook(8, {"source": "startup"}), "")

    def test_subagent_gets_no_note_but_the_priorities(self):
        out = self.run_hook(0, {"source": "compact", "agent_id": "a1"}, priorities="1. Fix checkout\n")
        self.assertNotIn("next: run the tests", out)
        self.assertIn("1. Fix checkout", out)


if __name__ == "__main__":
    unittest.main()
