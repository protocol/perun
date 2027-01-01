"""A card row without a value says why (#2748)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import os

os.environ["PERUN_VALUE_LINE"] = "off"  # a developer's own review record must not reach these tests

RECEIPT = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-ceo/scripts/weekly_receipt.py"


def rows(repo, *args):
    out = subprocess.run([sys.executable, str(RECEIPT), "--repo", repo, *args],
                         capture_output=True, text=True, check=True).stdout
    return {ln.split(":", 1)[0]: ln.split(":", 1)[1].split("[source")[0].strip() for ln in out.splitlines()[1:] if ":" in ln}


class Reasons(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = tmp.name
        subprocess.run(["git", "-C", self.d, "init", "-q"], check=True)

    def test_nothing_supplied(self):
        out = rows(self.d)
        self.assertEqual(out["Review findings"], "unknown (no --findings file)")
        self.assertEqual(out["Heavy-job holds"], "unknown (no --holds file)")
        self.assertEqual(out["Spend"], "unknown (no --spend export)")
        self.assertTrue(out["Tokens per PR"].startswith("unknown (no --session log);"), out["Tokens per PR"])

    def test_supplied_but_not_readable(self):
        gone = str(Path(self.d, "gone"))
        out = rows(self.d, "--findings", gone, "--holds", gone, "--spend", gone, "--session", gone)
        self.assertEqual(out["Review findings"], "unknown (--findings file not readable)")
        self.assertEqual(out["Heavy-job holds"], "unknown (--holds file not readable)")
        self.assertEqual(out["Spend"], "unknown (--spend export not readable)")
        self.assertTrue(out["Tokens per PR"].startswith("unknown (--session log not readable);"), out["Tokens per PR"])

    def test_an_empty_file_is_zero_not_unknown(self):
        empty = Path(self.d, "none.txt")
        empty.write_text("")
        self.assertEqual(rows(self.d, "--findings", str(empty))["Review findings"], "0")


if __name__ == "__main__":
    unittest.main()
