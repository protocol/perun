#!/usr/bin/env python3
"""lane_worktree.sh makes the lane branch with --no-track, so a git config that cannot be locked (sandboxed sessions)
does not leave a branch without a worktree. Throwaway repos under a temp dir only; PERUN_WT_ROOT points inside it."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

LW = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/lane_worktree.sh"


def git(cwd, *a, check=True):
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *a], cwd=cwd, check=check, capture_output=True, text=True)


class NoTrack(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.t = os.path.realpath(t.name)
        git(self.t, "init", "-q", "--bare", "-b", "main", self.t + "/origin.git")
        git(self.t, "clone", "-q", self.t + "/origin.git", self.t + "/clone")
        self.c = self.t + "/clone"
        git(self.c, "commit", "-q", "--allow-empty", "-m", "i"); git(self.c, "push", "-q", "origin", "HEAD:main"); git(self.c, "fetch", "-q", "origin")
        Path(self.c, ".git", "config.lock").write_text("")  # stands in for a config the sandbox will not let git lock
        env = mock.patch.dict(os.environ, {"PERUN_WT_ROOT": self.t + "/wt", "PERUN_AGENT_ID": "", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}); env.start(); self.addCleanup(env.stop)

    def test_old_form_fails_on_locked_config(self):
        self.assertNotEqual(git(self.c, "worktree", "add", "-b", "lane/y", self.t + "/y", "origin/main", check=False).returncode, 0)

    def test_script_makes_worktree_without_upstream(self):
        r = subprocess.run(["bash", str(LW), "x"], cwd=self.c, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = r.stdout.strip(); self.assertTrue(os.path.isdir(d))
        self.assertEqual(git(d, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "lane/x")
        self.assertEqual(git(d, "config", "--get", "branch.lane/x.merge", check=False).stdout, "")
        self.assertEqual(git(d, "status", "--porcelain").stdout, "")


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
