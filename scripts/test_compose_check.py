"""compose_check.py: all kept, one dropped, prefix collision, prose-only mention, label-first/negated bypasses, bold and list-marker lines, repeated index, extra index, N=0, unicode-digit N, other cwd."""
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
        r = run("3", "CR2 CONFIRMED High a.py:1\nCR1 CONFIRMED Low b.py:2\nCR3 UNCONFIRMED Medium c.py:3\nown finding\n")
        self.assertEqual(r.returncode, 0)

    def test_dropped(self):
        r = run("3", "CR1 CONFIRMED High a\nCR3 UNCONFIRMED Low c\n")
        self.assertEqual((r.returncode, r.stderr.strip()), (1, "compose: dropped CR2"))

    def test_prefix_not_matched(self):
        self.assertEqual(run("1", "CR10 CONFIRMED High only\n").returncode, 1)
        self.assertEqual(run("1", "XCR1 CONFIRMED High only\n").returncode, 1)
        self.assertEqual(run("1", "CR1 CONFIRMEDX High only\n").returncode, 1)

    def test_prose_mention_not_kept(self):
        self.assertEqual(run("2", "CR1 CONFIRMED High a\nown finding, dup of CR2\n").returncode, 1)

    def test_label_first_bypass_rejected(self):
        self.assertEqual(run("2", "CONFIRMED: CR1 CR2\n").returncode, 1)

    def test_negated_label_bypass_rejected(self):
        self.assertEqual(run("2", "CR1 CONFIRMED High a\nCR2 not CONFIRMED, dropped\n").returncode, 1)

    def test_header_credits_nothing(self):
        self.assertEqual(run("1", "## CONFIRMED CR1\n").returncode, 1)

    def test_repeated_index_credits_nothing(self):
        self.assertEqual(run("1", "CR1 CONFIRMED High a, same as CR1\n").returncode, 1)

    def test_bold_and_list_marker_lines(self):
        r = run("3", "- **CR1** CONFIRMED High a.py:1\n1. CR2: UNCONFIRMED Low b.py:2\n* **CR3 CONFIRMED** Medium c.py:3\n")
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_extra_index_ignored(self):
        self.assertEqual(run("1", "CR1 CONFIRMED High a\nCR9 CONFIRMED Low b\n").returncode, 0)

    def test_zero(self):
        self.assertEqual(run("0", "").returncode, 0)

    def test_usage(self):
        for n in ("x", "", "²", "01", "-1", "1.5"):
            self.assertEqual(run(n, "CR1 CONFIRMED High a").returncode, 2, n)

    def test_other_cwd(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run("1", "CR1 CONFIRMED High a\n", cwd=d).returncode, 0)


if __name__ == "__main__":
    unittest.main()
