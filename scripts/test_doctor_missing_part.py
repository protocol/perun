#!/usr/bin/env python3
"""perun_doctor names a file that a guard imports and that is not beside it. Without it one guard refuses every command and another checks none,
while each file a hook names is there. It happens after `git commit -am`, which leaves new files out, and with a copy made by hand."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from test_perun_doctor import ROOT, perun_doctor, rows

SCRIPTS = ".claude/skills/agentic-delivery/scripts"


class MissingPart(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo, self.home = self.tmp / "shop", self.tmp / "Jane Smith"
        self.home.mkdir()

    def hooks(self, root, *scripts):
        entries = [{"matcher": "Bash", "hooks": [{"type": "command", "command": f'python3 "{s}"'}]} for s in scripts]
        (root / ".claude").mkdir(parents=True, exist_ok=True)
        (root / ".claude/settings.local.json").write_text(json.dumps({"hooks": {"PreToolUse": entries}}))

    def row(self, root):
        return rows(root, self.home)["hook files exist"]

    def test_the_reader_of_the_guards(self):
        shutil.copytree(ROOT / SCRIPTS, self.repo / SCRIPTS, ignore=shutil.ignore_patterns("__pycache__"))
        self.hooks(self.repo, f"$CLAUDE_PROJECT_DIR/{SCRIPTS}/destructive_guard.py")
        self.assertEqual(self.row(self.repo), ("OK", "1 hook command(s) resolve"))
        (self.repo / SCRIPTS / "shell_text.py").rename(self.tmp / "away.py")
        self.assertEqual(self.row(self.repo), ("FAIL", f"missing: {SCRIPTS}/shell_text.py"))
        self.assertIn("--fix", perun_doctor.verdict([("FAIL", "hook files exist", "")], self.repo))

    def test_a_copy_made_by_hand(self):
        own = self.home / ".claude/hooks"
        self.hooks(self.home, "$HOME/.claude/hooks/bypass_guard.py", "$HOME/start.py")
        own.mkdir()
        (self.home / "start.py").write_text("import shell_text\n")  # not a script of Perun: not judged
        shutil.copy(ROOT / SCRIPTS / "bypass_guard.py", own)
        self.assertEqual(self.row(self.home), ("FAIL", "missing: $HOME/.claude/hooks/shell_text.py"))
        shutil.copy(ROOT / SCRIPTS / "shell_text.py", own)
        self.assertEqual(self.row(self.home), ("OK", "2 hook command(s) resolve"))
        (own / "shell_text.py").rename(self.tmp / "away.py")
        (own / "bypass_guard.py").write_text("import json\n")  # an older guard, which needs no reader
        self.assertEqual(self.row(self.home), ("OK", "2 hook command(s) resolve"))


if __name__ == "__main__":
    unittest.main()
