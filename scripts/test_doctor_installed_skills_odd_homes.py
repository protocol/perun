#!/usr/bin/env python3
"""perun_doctor `installed skills` row on odd homes: an unreadable tool folder and a skill link that points at itself are left out and
do not stop the command. Without the os.path calls it stops with PermissionError on Python 3.13 and older, and with RuntimeError
(symlink loop) on 3.12 and older; newer versions pass either way. A home folder that is the repo itself is listed once."""
import shutil
import tempfile
import unittest
from pathlib import Path

from test_perun_doctor import rows


class OddHomes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo, self.home = self.tmp / "r", self.tmp / "h"
        self.home.mkdir()
        skill = self.repo / ".cursor/skills/deep-code-review"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: deep-code-review\nversion: 1.700.0\n---\n")

    def row(self, home):
        return rows(self.repo, home)["installed skills"]

    def test_unreadable_folder(self):
        locked = self.home / ".codex/skills"
        locked.mkdir(parents=True)
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o755)
        self.assertEqual(self.row(self.home), ("INFO", ".cursor: 1 skill, 1.700.0"))

    def test_link_loop(self):
        (self.repo / ".claude/skills").mkdir(parents=True)
        (self.repo / ".claude/skills/deep-code-review").symlink_to("deep-code-review")
        self.assertEqual(self.row(self.home), ("INFO", ".cursor: 1 skill, 1.700.0"))

    def test_home_is_the_repo(self):
        self.assertEqual(self.row(self.repo), ("INFO", ".cursor: 1 skill, 1.700.0"))


if __name__ == "__main__":
    unittest.main()
