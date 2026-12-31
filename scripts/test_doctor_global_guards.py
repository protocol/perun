#!/usr/bin/env python3
"""perun_doctor on a home folder after `install.sh --global-guards`: it finds the files that a hook names through $HOME, names one that is
really gone, and says that these guards run in every project. A made-up home folder with a space in its name; the real one is not read."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_perun_doctor import HAS_JQ, ROOT, perun_doctor, rows

SCRIPTS = ".claude/skills/agentic-delivery/scripts"


@unittest.skipUnless(HAS_JQ, "install.sh --global-guards needs jq")
class GlobalGuards(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "Jane Smith"
        shutil.copytree(ROOT / SCRIPTS, self.home / SCRIPTS, ignore=shutil.ignore_patterns("__pycache__"))
        local = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f'python3 "$CLAUDE_PROJECT_DIR/{SCRIPTS}/reply_cap.py"'}]}]}}
        (self.home / ".claude/settings.local.json").write_text(json.dumps(local))

    def option(self, name):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        p = subprocess.run(["bash", str(ROOT / "install.sh"), name], capture_output=True, text=True, env={**env, "HOME": str(self.home)})
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_files_named_through_home(self):
        for name in ("--global-guards", "--global-rules"):
            self.option(name)
            self.assertEqual(rows(self.home, self.home)["hook files exist"][0], "OK", name)
        (self.home / ".claude/perun-rules/reply_cap.py").unlink()
        self.assertEqual(rows(self.home, self.home)["hook files exist"], ("FAIL", "missing: $HOME/.claude/perun-rules/reply_cap.py"))

    def test_says_which_guards_run_everywhere(self):
        first = [("INFO", "home hooks", rows(self.home, self.home)["home hooks"][1])]
        self.assertIn("run install.sh --global-guards", first[0][2])
        self.assertEqual(perun_doctor.verdict(first, self.home), "Healthy, but the guards of this home install run only in sessions started in the home folder.")
        self.option("--global-guards")
        then = [("INFO", "home hooks", rows(self.home, self.home)["home hooks"][1])]
        self.assertIn("Guards that run in every project: 3,", then[0][2])
        self.assertEqual(perun_doctor.verdict(then, self.home), "Healthy: nothing needs attention.")
        (self.home / ".claude/settings.local.json").write_text("{}")  # a home install without the operating layer
        self.assertTrue(rows(self.home, self.home)["home hooks"][1].startswith("Guards that run in every project: 3,"))


if __name__ == "__main__":
    unittest.main()
