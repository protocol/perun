#!/usr/bin/env python3
"""--full reads JSON files in sample folders: a valid one gives no row, a broken one an invalid-json row hinted likely-fixture. Fictional files."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
FILES = {"fixtures/ok.json": '{"a": 1}\n', "testdata/bad.json": "{,}\n", "e2e/bad.json": "[1,,]\n", "app/bad.json": "{,}\n", "mocks/tsconfig.json": "// c\n{}\n"}


class SampleJson(unittest.TestCase):
    def test_rows(self):
        with tempfile.TemporaryDirectory() as t:
            for n, s in FILES.items():
                Path(t, n).parent.mkdir(parents=True, exist_ok=True)
                Path(t, n).write_text(s)
            for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "f"]):
                subprocess.run(["git", "-C", t, *a], check=True, capture_output=True)
            r = subprocess.run(["bash", str(S / "review_checks.sh"), "--full", "--repo", t], capture_output=True, text=True, env=dict(os.environ, PATH="/usr/bin:/bin"))
        got = {x["file"]: (x["rule"], x.get("hint")) for x in json.loads(r.stdout) if x["tool"] == "jq"}
        self.assertEqual(got, {"testdata/bad.json": ("invalid-json", "likely-fixture"), "e2e/bad.json": ("invalid-json", "likely-fixture"), "app/bad.json": ("invalid-json", None)})


if __name__ == "__main__":
    unittest.main()
