#!/usr/bin/env python3
"""The ruff line of python39-compat.sh refuses syntax inside f-string braces that Python 3.9 cannot parse, and CI runs it."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SH = ROOT / "scripts/ci-tests.d/python39-compat.sh"


class RuffLine(unittest.TestCase):
    def test_ci_step(self):
        self.assertIn("run: bash scripts/ci-tests.d/python39-compat.sh", (ROOT / ".github/workflows/ci.yml").read_text())

    @unittest.skipUnless(shutil.which("ruff"), "ruff not installed")
    def test_same_quote_exits_1(self):
        line = [x for x in SH.read_text().splitlines() if "ruff check" in x]
        self.assertEqual(len(line), 1)
        for src, rc in (('d = {"a": 1}\nprint(f"{d["a"]}")\n', 1), ('d = {"a": 1}\nprint(f"{d[\'a\']}")\n', 0)):
            with tempfile.TemporaryDirectory() as t:
                Path(t, ".claude/skills").mkdir(parents=True)
                Path(t, ".claude/skills/a.py").write_text(src)
                r = subprocess.run(["bash", "-euo", "pipefail", "-c", line[0]], cwd=t, capture_output=True, text=True)
                self.assertEqual(r.returncode, rc, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
