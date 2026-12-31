"""A council record written in a git worktree survives `git worktree remove`: close keeps a copy in the main checkout."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_council_round import RESULTS, run


class WorktreeRecord(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main, self.tree = Path(tmp.name).resolve() / "main", Path(tmp.name).resolve() / "tree"
        self.git("init", "-q", str(self.main), cwd=tmp.name)
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "a")
        self.git("worktree", "add", "-q", str(self.tree), "-b", "lane")
        self.kept = self.main / ".perun/decisions/kept"

    def git(self, *args, cwd=None):
        subprocess.run(["git", *args], cwd=cwd or self.main, check=True, capture_output=True)

    def round(self):
        self.assertEqual(run("new", "step", "--root", str(self.tree)).returncode, 0)
        folder, = (self.tree / ".perun/rounds").glob("*-step")
        packet = folder / "packet.md"
        text = packet.read_text().replace("# <the question>", "# Ship it?")
        packet.write_text(text.replace("-->\n", "-->\nfilled in\n"))
        for name in RESULTS:
            (folder / f"{name}.md").write_text("Verdict: HOLD not yet\n")
        return folder

    def test_the_copy_outlives_the_worktree(self):
        folder = self.round()
        r = run("close", str(folder))
        self.assertEqual(r.returncode, 0, r.stderr)
        run("close", str(folder))
        self.git("worktree", "remove", str(self.tree))
        copy, = self.kept.glob("*.md")
        self.assertIn("council: HOLD not yet", copy.read_text())
        self.assertEqual(len(list(self.kept.glob("*.old"))), 1)
        self.assertEqual(list(self.kept.parent.glob("*.md")), [])  # the 30-minute decision gate does not count it
        self.assertEqual((self.kept / ".gitignore").read_text(), "*\n")

    def test_a_main_checkout_that_refuses_the_write_is_named(self):
        folder = self.round()
        (self.main / ".perun").write_text("in the way")
        r = run("close", str(folder))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("git worktree remove", r.stderr)
        self.assertTrue(list((self.tree / ".perun/decisions").glob("*.md")))


if __name__ == "__main__":
    unittest.main()
