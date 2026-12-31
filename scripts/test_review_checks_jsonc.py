#!/usr/bin/env python3
"""review_checks.sh jq step: comments and end commas in tsconfig, jsconfig, devcontainer and .vscode files are no invalid-json row. Fictional files only."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
SILENT = {
    "tsconfig.json": '// comment line\n{\n  "a": 1, // after a value\n  /* between */ "b": [1, 2,],\n  "u": "https://example.com/x", /*\n block */\n}\n',
    "tsconfig.build.json": '{"a": "q\\"//", "b": {"c": true,},}\n',
    "web/jsconfig.json": '{"a": null /* c */ ,\n}\n',
    ".devcontainer/devcontainer.json": '{"a": 1,} // end\n',
    ".devcontainer.json": '{"a": [{},],}\n',
    "pkg/.vscode/settings.json": '// x\n{"a": -1.5e3,}\n',
}
REPORTED = {
    "tsconfig.1.json": "[,]\n",
    "tsconfig.2.json": "{,}\n",
    "tsconfig.3.json": "1/*x*/2\n",
    "tsconfig.4.json": '{"a":1} /* cut off\n',
    "tsconfig.5.json": '{"a":"never closes}\n',
    "tsconfig.6.json": '// c\n{"a" 1}\n',
    "tsconfig.7.json": '{"a":1,,}\n',
    "tsconfig.8.json": '{"a":,}\n',
    "tsconfig.9.json": '// only a comment\n',
    "tsconfig.bom.json": '\ufeff// c\n{"a":1}\n',
    "package.json": '{"a":1,}\n',
    "settings.json": '// x\n{}\n',
    "tsconfig.d/other.json": '// x\n{}\n',
}


class JsonWithComments(unittest.TestCase):
    def test_rows(self):
        with tempfile.TemporaryDirectory() as t:
            for n, s in {**SILENT, **REPORTED}.items():
                p = Path(t, n)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(s, encoding="utf-8")
            for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "f"]):
                subprocess.run(["git", "-C", t, *a], check=True, capture_output=True)
            r = subprocess.run(["bash", str(S / "review_checks.sh"), "--full", "--repo", t], capture_output=True, text=True, env=dict(os.environ, PATH="/usr/bin:/bin"))
        rows = [x for x in json.loads(r.stdout) if x["rule"] == "invalid-json"]
        self.assertEqual(sorted(x["file"] for x in rows), sorted(REPORTED))


if __name__ == "__main__":
    unittest.main()
