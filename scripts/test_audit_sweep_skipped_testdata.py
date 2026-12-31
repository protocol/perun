#!/usr/bin/env python3
"""A Python file under testdata/ that the --full audit skips keeps the exact skip message, so it does not block audit_sweep. Stub scanners, fictional files."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(S))
sys.dont_write_bytecode = True
import audit_sweep  # noqa: E402


class SkippedTestdata(unittest.TestCase):
    def test_no_blocking_gap(self):
        with tempfile.TemporaryDirectory() as t:
            repo, stubs = Path(t, "r"), Path(t, "bin")
            (repo / "testdata").mkdir(parents=True)
            stubs.mkdir()
            (repo / "testdata/c.py").write_text("x = 1\n")
            for name, out in (("bandit", '{"results":[]}'), ("ruff", "[]")):
                (stubs / name).write_text("#!/bin/sh\necho '%s'\n" % out)
                (stubs / name).chmod(0o755)
            for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "f"]):
                subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
            old, os.environ["PATH"] = os.environ["PATH"], "%s:/usr/bin:/bin" % stubs
            try:
                blocking = audit_sweep.scan(str(repo), None, True)[3]
            finally:
                os.environ["PATH"] = old
        self.assertNotIn("bandit", blocking)
        self.assertNotIn("ruff-security", blocking)


if __name__ == "__main__":
    unittest.main()
