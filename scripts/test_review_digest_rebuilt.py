#!/usr/bin/env python3
"""Tests: a branch rebuilt into one commit with the reviewed tree is covered by that review; one that lost a main fix is not."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/review_digest.py"
ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")


class Rebuilt(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = tmp.name
        self.git("init", "-q", "-b", "main")
        self.base = self.commit("a.txt", "base")
        self.git("checkout", "-q", "-b", "feature")
        self.commit("b.txt", "one")
        self.since = self.commit("b.txt", "two")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=ENV, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, name, text):
        Path(self.repo, name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", text)
        return self.git("rev-parse", "HEAD")

    def digest(self, parent, tree=None):
        """One commit holding the reviewed tree (or `tree`) on top of `parent`; run the digest on it."""
        head = self.git("commit-tree", tree or f"{self.since}^{{tree}}", "-p", parent, "-m", "rebuilt")
        return subprocess.run([sys.executable, str(SCRIPT), "--since", self.since, "--head", head],
                              cwd=self.repo, env=ENV, capture_output=True, text=True)

    def test_squash_on_the_same_base_is_covered(self):
        p = self.digest(self.base)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, f"same file content as {self.since[:12]}: that review covers the files; "
                                   "commit messages were not read\n")

    def test_dropped_main_fix_still_exits_2(self):
        self.git("checkout", "-q", "main")
        fix = self.commit("a.txt", "fix")
        p = self.digest(fix)
        self.assertEqual(p.returncode, 2, p.stdout)

    def test_other_content_exits_2(self):
        self.commit("b.txt", "three")
        self.assertEqual(self.digest(self.base, self.git("rev-parse", "HEAD^{tree}")).returncode, 2)

    def test_two_commits_exit_2(self):
        first = self.git("commit-tree", f"{self.since}~1^{{tree}}", "-p", self.base, "-m", "not reviewed")
        self.assertEqual(self.digest(first).returncode, 2)

    def test_parent_not_on_main_exits_2(self):
        self.assertEqual(self.digest(self.git("rev-parse", f"{self.since}~1")).returncode, 2)


if __name__ == "__main__":
    unittest.main()
