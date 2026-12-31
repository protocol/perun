#!/usr/bin/env python3
"""review_gate.py check names the checks listed in the project's .pool-gaps.txt on stderr, without changing its exit code. Offline."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RG = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/review_gate.py"
LINE = "review_gate: the test pool does not run: A, B; a green pool says nothing about them\n"


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.repo = Path(self.t.name) / "repo"
        (self.repo / "sub").mkdir(parents=True)
        self.env = {**os.environ, "GH": "false", "REVIEW_DIR": str(Path(self.t.name) / "rev"),
                    "PERUN_POLICY": str(Path(self.t.name) / "p.json")}
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)

    def tearDown(self):
        self.t.cleanup()

    def check(self, mode="warn", cwd=None):
        Path(self.env["PERUN_POLICY"]).write_text('{"review_gate": "%s"}' % mode)
        r = subprocess.run([sys.executable, str(RG), "check", "1", "--head", "a" * 40], cwd=cwd or self.repo,
                           env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout, r.stderr

    def gaps(self, text="# why\n\nA\n  B  \n  # not a check\n"):
        (self.repo / ".pool-gaps.txt").write_text(text)

    def test_listed_checks_are_named_and_exit_code_is_unchanged(self):
        for mode, rc in (("warn", 0), ("enforce", 1)):
            (self.repo / ".pool-gaps.txt").unlink(missing_ok=True)
            code, out, err = self.check(mode)
            self.gaps()
            self.assertEqual(self.check(mode), (rc, out, LINE + err))
            self.assertEqual(code, rc)

    def test_found_from_a_subdirectory(self):
        self.gaps()
        self.assertIn(LINE, self.check(cwd=self.repo / "sub")[2])

    def test_off_prints_nothing(self):
        self.gaps()
        self.assertEqual(self.check("off"), (0, "", ""))

    def test_no_file_or_no_listed_check_adds_nothing(self):
        plain = self.check()
        self.assertNotIn("test pool", plain[2])
        self.gaps("# only a comment\n\n")
        self.assertEqual(self.check(), plain)

    def test_unreadable_file_never_stops_the_check(self):
        plain = self.check()
        (self.repo / ".pool-gaps.txt").mkdir()
        self.assertEqual(self.check(), plain)

    def test_control_characters_and_bad_bytes_are_not_printed_raw(self):
        (self.repo / ".pool-gaps.txt").write_bytes(b"A\x1b[2J\xff\n")
        code, _, err = self.check()
        self.assertEqual(code, 0)
        self.assertIn("the test pool does not run: A[2J", err)
        self.assertNotIn("\x1b", err)


if __name__ == "__main__":
    unittest.main()
