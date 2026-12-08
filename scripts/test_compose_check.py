"""compose_check.py: all kept, one dropped, prefix collision, prose-only mention, extra index, N=0, unicode-digit N, other cwd."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/compose_check.py"


def run(n, text, cwd=None):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), n], input=text, capture_output=True, text=True, cwd=cwd)


class ComposeCheck(unittest.TestCase):
    def test_all_kept(self):
        r = run("3", "CONFIRMED CR2 a.py:1\nCONFIRMED CR1 b.py:2\nUNCONFIRMED CR3 c.py:3\nown finding\n")
        self.assertEqual(r.returncode, 0)

    def test_dropped(self):
        r = run("3", "CONFIRMED CR1 a\nUNCONFIRMED CR3 c\n")
        self.assertEqual((r.returncode, r.stderr.strip()), (1, "compose: dropped CR2"))

    def test_prefix_not_matched(self):
        self.assertEqual(run("1", "CONFIRMED CR10 only\n").returncode, 1)
        self.assertEqual(run("1", "CONFIRMED XCR1 only\n").returncode, 1)

    def test_prose_mention_not_kept(self):
        self.assertEqual(run("2", "CONFIRMED CR1 a\nown finding, dup of CR2\n").returncode, 1)

    def test_extra_index_ignored(self):
        self.assertEqual(run("1", "CONFIRMED CR1 a\nCONFIRMED CR9 b\n").returncode, 0)

    def test_zero(self):
        self.assertEqual(run("0", "").returncode, 0)

    def test_usage(self):
        for n in ("x", "", "²", "01", "-1", "1.5"):
            self.assertEqual(run(n, "CONFIRMED CR1").returncode, 2, n)

    def test_other_cwd(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run("1", "CONFIRMED CR1 a\n", cwd=d).returncode, 0)


if __name__ == "__main__":
    unittest.main()
