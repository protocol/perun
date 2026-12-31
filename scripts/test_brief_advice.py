#!/usr/bin/env python3
"""subagent_brief_lint advice lines: added context only, never a block. Offline."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

LINT = pathlib.Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/subagent_brief_lint.py"


class Advice(unittest.TestCase):
    def advice(self, prompt):
        with tempfile.TemporaryDirectory() as c:
            r = subprocess.run([sys.executable, "-I", str(LINT)], capture_output=True, text=True,
                               input=json.dumps({"tool_name": "Agent", "tool_input": {"prompt": prompt}}),
                               env={"XDG_CACHE_HOME": c, "CLAUDE_PROJECT_DIR": c, "HOME": c})
        self.assertEqual((r.returncode, r.stderr), (0, ""), prompt)
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""

    def test_wait_without_handing_back(self):
        for p in ['Run the suite after 11:00.', 'Wait until 23:15, then measure.', 'When the other run has ended, run the whole suite.', 'Once the release lane is merged, rebase and test.', "Wait for the other session's run to finish, then start."]:
            self.assertIn('no wait in the background', self.advice(p), p)
        for p in ['Another release runs on this Mac until about 11:15: at most 2 processes.', 'After 11:00 run it; no wait in the background: hand in and name the open step.', 'When the test run is finished, read its log.', 'A brief that says "after 11:00" gets a line.', 'Fix the parser.']:
            self.assertNotIn('no wait in the background', self.advice(p), p)

    def test_build_brief_without_search_line(self):
        for p in ['Add an endpoint for the export.', 'Please build a new script that counts rows.', 'Create a status page.', 'Implement one more check for empty files.']:
            self.assertIn('exists already?', self.advice(p), p)
        for p in ["Add an endpoint.\nexists already? 'export' -> 0 hits, source read at 09:00", 'Add a test for the parser.', 'Fix the page header.', 'Read the script and report.', 'Do not add a new check.']:
            self.assertNotIn('exists already?', self.advice(p), p)

    def test_cleanup_brief_without_proven_list(self):
        for p in ['Clean up the disk.', 'Delete the merged branches.', 'Prune old worktrees.', 'Free up disk space.']:
            self.assertIn('proven list', self.advice(p), p)
        for p in ['Delete nothing; hand back a proven list of old worktrees.', 'Do not delete the merged branches.', 'Clean up the disk: list only, the person clears.', 'Remove the unused import.', 'Run the cleanup test.']:
            self.assertNotIn('proven list', self.advice(p), p)


if __name__ == "__main__":
    unittest.main()
