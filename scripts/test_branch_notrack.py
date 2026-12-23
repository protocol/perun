"""Tests for branch_notrack.py on a temp fixture repo whose config cannot be locked."""
import os, subprocess, sys, tempfile, unittest
H = os.path.join(os.path.dirname(__file__), "..", ".claude/skills/agentic-delivery/scripts/branch_notrack.py")
E = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def g(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, env=E, capture_output=True, text=True)


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        o, c = os.path.join(self.d, "o"), os.path.join(self.d, "c")
        os.mkdir(o)
        g(o, "init", "-q", "-b", "main")
        g(o, "commit", "-q", "--allow-empty", "-m", "i")
        subprocess.run(["git", "clone", "-q", o, c], env=E)
        self.c = c
        open(os.path.join(c, ".git", "config.lock"), "w").close()

    def test_plain_checkout_half_applies(self):
        g(self.c, "checkout", "-b", "x", "origin/main")
        head = g(self.c, "symbolic-ref", "--short", "HEAD").stdout.strip()
        self.assertNotEqual(head, "x")

    def test_helper_finishes_switch(self):
        p = subprocess.run([sys.executable, H, "x", "origin/main"], cwd=self.c, env=E, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(g(self.c, "symbolic-ref", "--short", "HEAD").stdout.strip(), "x")
        self.assertEqual(g(self.c, "status", "--porcelain").stdout, "")

    def test_helper_fails_on_bad_start(self):
        p = subprocess.run([sys.executable, H, "y", "nope"], cwd=self.c, env=E, capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)

    def test_existing_branch_other_tip_not_moved(self):
        g(self.c, "commit", "-q", "--allow-empty", "-m", "z")
        g(self.c, "branch", "x")
        g(self.c, "reset", "-q", "--hard", "origin/main")
        g(self.c, "commit", "-q", "--allow-empty", "-m", "w")
        before = g(self.c, "rev-parse", "HEAD").stdout
        p = subprocess.run([sys.executable, H, "x", "origin/main"], cwd=self.c, env=E, capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(g(self.c, "rev-parse", "HEAD").stdout, before)
        self.assertEqual(g(self.c, "symbolic-ref", "--short", "HEAD").stdout.strip(), "main")

    def test_existing_branch_at_start_point_is_adopted(self):
        g(self.c, "branch", "--no-track", "x", "origin/main")
        p = subprocess.run([sys.executable, H, "x", "origin/main"], cwd=self.c, env=E, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(g(self.c, "symbolic-ref", "--short", "HEAD").stdout.strip(), "x")
        self.assertEqual(g(self.c, "status", "--porcelain").stdout, "")

    def test_half_applied_state_finished(self):
        open(os.path.join(self.c, "f"), "w").write("f")
        g(self.c, "add", "f")
        g(self.c, "commit", "-q", "-m", "f")
        g(self.c, "branch", "x", "origin/main")
        g(self.c, "read-tree", "-m", "-u", "x")
        p = subprocess.run([sys.executable, H, "x", "origin/main"], cwd=self.c, env=E, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(g(self.c, "symbolic-ref", "--short", "HEAD").stdout.strip(), "x")

    def test_untracked_file_ok(self):
        open(os.path.join(self.c, "u"), "w").write("u")
        p = subprocess.run([sys.executable, H, "x", "origin/main"], cwd=self.c, env=E, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
