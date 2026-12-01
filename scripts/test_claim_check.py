"""Tests for claim_check.py on a temp fixture of 5 matching rows."""
import os, subprocess, sys, tempfile, unittest
H = os.path.join(os.path.dirname(__file__), "..", ".claude/skills/agentic-delivery/scripts/claim_check.py")


def run(n, *cmd):
    return subprocess.run([sys.executable, H, "--claimed", str(n), "--", *cmd], capture_output=True, text=True)


class T(unittest.TestCase):
    def setUp(self):
        self.f = os.path.join(tempfile.mkdtemp(), "rows.txt")
        with open(self.f, "w") as fh:
            fh.write("bad\n" * 5 + "ok\n")

    def test_claim_zero_vs_five_fails_printing_both(self):
        p = run(0, "grep", "-c", "bad", self.f)
        self.assertEqual(p.returncode, 1)
        self.assertIn("claimed 0, measured 5", p.stdout)

    def test_match_passes(self):
        self.assertEqual(run(5, "grep", "-c", "bad", self.f).returncode, 0)

    def test_no_integer_cannot_check(self):
        self.assertEqual(run(0, "echo", "none").returncode, 2)

    def test_nonzero_exit_prints_rc(self):
        p = run(0, sys.executable, "-c", "import sys; sys.exit(3)")
        self.assertEqual(p.returncode, 2)
        self.assertIn("cannot measure: rc=3", p.stdout)

    def test_zero_exit_no_integer_prints_reason(self):
        p = run(0, "echo", "none")
        self.assertIn("cannot measure: no integer in stdout", p.stdout)

    def test_missing_command_cannot_check(self):
        p = run(0, "no-such-cmd-xyz")
        self.assertEqual(p.returncode, 2)
        self.assertIn("cannot measure:", p.stdout)
        self.assertNotIn("Traceback", p.stderr)

    def test_non_executable_command_cannot_check(self):
        p = run(0, self.f)
        self.assertEqual(p.returncode, 2)
        self.assertIn("cannot measure:", p.stdout)


if __name__ == "__main__":
    unittest.main()
