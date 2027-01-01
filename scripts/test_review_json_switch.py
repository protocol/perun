#!/usr/bin/env python3
"""REVIEW_JSON=1 gives the JSON on a terminal too, for an agent host that runs commands in one of its own.
Runs the one line of review_checks.sh that picks the form, with "stdout is a terminal" forced. Run: python3 scripts/test_review_json_switch.py"""
import subprocess
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/review_checks.sh").read_text()
LINE = next(line for line in SRC.splitlines() if line.startswith("person=;"))


class JsonSwitch(unittest.TestCase):
    def pick(self, env):
        code = "short=0\n%s\necho \"$person\"" % LINE.replace("[ ! -t 1 ]", "false")
        return subprocess.run(["bash", "-c", code], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", **env}, check=True).stdout.strip()

    def test_terminal_gets_the_summary(self):
        self.assertEqual(self.pick({}), "--person")

    def test_switch_forces_json(self):
        self.assertEqual(self.pick({"REVIEW_JSON": "1"}), "")


if __name__ == "__main__":
    unittest.main()
