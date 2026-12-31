#!/usr/bin/env python3
"""--full writes one not-checked row per skipped folder and scanner; every skipped file lies under one of them. Stub scanners, fictional files."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
NOISE = ["fixtures/a.py", "fixtures/b.py", "fixtures/deep/c.py", "pkg/mocks/d.py", "pkg/mocks/e.py"]


class SkipFolders(unittest.TestCase):
    def test_one_row_per_folder(self):
        with tempfile.TemporaryDirectory() as t:
            repo, stubs = Path(t, "r"), Path(t, "bin")
            stubs.mkdir()
            for n in NOISE:
                (repo / n).parent.mkdir(parents=True, exist_ok=True)
                (repo / n).write_text("x = 1\n")
            (stubs / "bandit").write_text("#!/bin/sh\necho '{\"results\":[]}'\n")
            (stubs / "bandit").chmod(0o755)
            for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "f"]):
                subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
            r = subprocess.run(["bash", str(S / "review_checks.sh"), "--full", "--repo", str(repo)], capture_output=True, text=True, env=dict(os.environ, PATH="%s:/usr/bin:/bin" % stubs))
        self.assertEqual(sorted(x["file"] for x in json.loads(r.stdout) if x["tool"] == "bandit" and x["rule"] == "not-checked"), ["fixtures/", "pkg/mocks/"])
        self.assertIn("bandit skipped 5 file(s)", r.stderr)


if __name__ == "__main__":
    unittest.main()
