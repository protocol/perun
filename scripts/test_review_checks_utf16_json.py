#!/usr/bin/env python3
"""A UTF-16 JSON file is an invalid-json row in --full and in a change review, small or batched. Fictional files."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/review_checks.sh"


class Utf16(unittest.TestCase):
    def test_every_mode(self):
        with tempfile.TemporaryDirectory() as t:
            git = lambda *a: subprocess.run(["git", "-C", t, "-c", "user.email=a@example.com", "-c", "user.name=Acme", *a], check=True, capture_output=True)
            Path(t, "a.txt").write_text("a\n")
            git("init", "-q"), git("add", "."), git("commit", "-qm", "base"), git("branch", "base")
            Path(t, "u.json").write_bytes('{"a": 1}'.encode("utf-16"))
            Path(t, "ok.json").write_text('{"a": 1}')
            git("add", "."), git("commit", "-qm", "files")
            for args, batch in ((["--full"], "200"), (["--base", "base"], "200"), (["--base", "base"], "1")):  # 1: the batched path of a change with more than 200 files
                with self.subTest(args=args, batch=batch):
                    r = subprocess.run(["bash", str(HUB), "--repo", t, *args], capture_output=True, text=True, env=dict(os.environ, PATH="/usr/bin:/bin", REVIEW_OFFLINE="1", REVIEW_BATCH_MIN=batch))
                    self.assertEqual([x["file"] for x in json.loads(r.stdout) if x["rule"] == "invalid-json"], ["u.json"])


if __name__ == "__main__":
    unittest.main()
