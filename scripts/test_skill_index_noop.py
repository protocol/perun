#!/usr/bin/env python3
"""cmd_generate must not rewrite an INDEX that is already text-identical (mtime kept, no write on a read-only tree) and must
still create a missing one. Fixture tree is synthetic."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import skill_index as si  # noqa: E402


def generate(root):
    with contextlib.redirect_stdout(io.StringIO()):
        return si.cmd_generate(root)


class GenerateNoop(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        skill = self.root / ".claude/skills/widget"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: widget\ndescription: Use when testing.\n---\n\n# Widget\n", encoding="utf-8")
        self.index = self.root / ".claude/skills/INDEX.md"

    def tearDown(self):
        self.td.cleanup()

    def test_up_to_date_index_keeps_mtime(self):
        generate(self.root)
        os.utime(self.index, ns=(10**9, 10**9))
        generate(self.root)
        self.assertEqual(self.index.stat().st_mtime_ns, 10**9)

    def test_missing_index_is_created(self):
        generate(self.root)
        self.index.unlink()
        generate(self.root)
        self.assertTrue(self.index.exists())


if __name__ == "__main__":
    unittest.main()
