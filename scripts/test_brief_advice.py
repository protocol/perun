#!/usr/bin/env python3
"""subagent_brief_lint advice lines: added context only, never a block. Offline."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

LINT = pathlib.Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/subagent_brief_lint.py"


# Everyday briefs (made-up text) and the one line each should get, or None.
TABLE = (
    ('Add a check for empty input in parse_row and a test for it. Hand back the diff.', 'build'),
    ('Add a null check before reading user.name in src/profile.ts. Run that test.', None),
    ('Create a script that prints the ten largest files under src/. Report the output.', 'build'),
    ('Implement the export endpoint as the ticket says. Reuse the existing serializer.', 'build'),
    ('Fix the failing login test. Do not add a new script; change only the fixture.', None),
    ("Fix the flaky test. Don't add a check that only hides it.", None),
    ('Review the diff of branch fix/export. Say whether the author had to add a new script at all. Read only.', None),
    ('Review only: is there a reason to add a check for this in CI? Answer yes or no with file:line. Change nothing.', None),
    ('Investigate why the build fails. No need to add a check yet, just find the cause.', None),
    ('Find where we validate emails. Read only. Report file:line.', None),
    ('Write a test for the date parser edge cases.', None),
    ('Write a short summary of what the settings page does.', None),
    ('Add an index to the orders table and show the query plan.', None),
    ('Add a button to the settings page that resets the filters.', None),
    ('Update the README section on setup. Do not create a page for it.', None),
    ('Refactor load_config into two functions. Keep behaviour. Run the tests.', None),
    ('Add a flag --dry-run to the sync script and document it.', None),
    ('The user wants to know how long it would take to build a status page. Estimate only, no code.', None),
    ('Build the project and report the first error verbatim.', None),
    ('Add logging to the retry path in client.py.', None),
    ('Create a migration for the new column and run it on the test database.', None),
    ('Write a one page plan for the cache change. No code.', None),
    ('The nightly job failed after 02:30. Read logs/cron.log and find the first error. Read only.', None),
    ('Errors started at 14:05 in production logs. Correlate with the deploy list and name the commit.', None),
    ('Users see a slow dashboard starting at 9:00 every Monday. Find the query responsible.', None),
    ('The test passes before midnight and fails after 00:00 UTC. Find the timezone bug.', None),
    ('Summarise commits merged after 18:00 yesterday. Read only.', None),
    ('Memory grew once the run ended and the session closed. Find the leak in the cleanup code.', None),
    ('When the other session is done, what should the UI show? Read session.ts and answer.', None),
    ('Run the unit tests now and report failures. Finish by 15:30.', None),
    ('Hand in by 15:30, at most 6 short lines. Read the diff and find one regression.', None),
    ('Review the PR. Report within 20 minutes.', None),
    ('Fix the parser. No time limit. Report when green.', None),
    ('Start at 16:00 and run the benchmark.', 'wait'),
    ('Wait until the release lane is merged, then rebase.', 'wait'),
    ('Do not wait for the other run to finish; run your own single test file.', None),
    ('Meeting notes say the fix ships after 11:00. Draft the changelog line for it.', None),
    ('Clean up the worktrees that are merged.', 'clean'),
    ('List stale branches older than 30 days. Read only.', None),
    ('Delete the old files in dist/ before building, as the build script already does. Then run npm run build.', None),
    ('Remove the old files that the refactor replaced, update the imports and run the tests.', None),
    ('Fix the bug where the app fails to delete finished copies. Add a regression test.', None),
    ('Review the cleanup function: does it remove stale folders it should keep? Read only.', None),
    ('Free up disk: tell me what takes the most space. Change nothing.', None),
    ('Rename getUser to fetchUser everywhere and run the tests.', None),
    ('Search the repo for uses of the deprecated API and list file:line.', None),
    ('Run the linter and fix the warnings in src/api only.', None),
)
MARKS = {"wait": "no wait in the background", "build": "exists already?", "clean": "proven list"}
KNOWN_MISSES = 1  # "Implement the export endpoint": "the <noun>" is left out, it would also catch "add the script to CI"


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

    def test_rate_on_everyday_briefs(self):
        false, missed = [], []
        for brief, right in TABLE:
            said = self.advice(brief)
            got = {k for k, mark in MARKS.items() if mark in said}
            false += [(k, brief) for k in got - {right}]
            if right and right not in got:
                missed.append(brief)
        self.assertLessEqual(len(false), 2, false)
        self.assertLessEqual(len(missed), KNOWN_MISSES, missed)


if __name__ == "__main__":
    unittest.main()
