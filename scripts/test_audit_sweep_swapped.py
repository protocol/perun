#!/usr/bin/env python3
"""A dependency or install command swapped by a rewritten history is a new finding of audit_sweep, although the row no longer quotes it. The real dep_risk.py, a stub hub, fictional files."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
HUB = """#!/bin/bash
git ls-files | python3 "%s/dep_risk.py" --base "$(git hash-object -t tree /dev/null)" | jq -Rn '[inputs | split("\\t") | {tool: "dep-risk", file: .[0], line: (.[1] | tonumber), rule: .[2], message: .[3], text: .[3]}]'
"""


class Swapped(unittest.TestCase):
    def test_swapped_source_after_a_rewritten_history(self):
        with tempfile.TemporaryDirectory() as t:
            repo, hub = Path(t, "r"), Path(t, "hub.sh")
            repo.mkdir()
            hub.write_text(HUB % S)

            def commit(owner, command, word, *how):
                (repo / "requirements.txt").write_text(f"# coding: nosuch\ngit+https://bot:{word}@git.example.com/{owner}/two.git@v1#egg=two\n")
                (repo / "package.json").write_text(json.dumps({"scripts": {"postinstall": command}}, indent=1))
                for a in (["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "f", *how]):
                    subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)

            def sweep():
                r = subprocess.run([sys.executable, str(S / "audit_sweep.py"), "--state", str(Path(t, "s.json")), "--local", str(repo)], cwd=repo,
                                   env=dict(os.environ, AUDIT_SWEEP_CHECKS=str(hub)), capture_output=True, text=True)
                return sorted(x.split("\t")[3] for x in r.stdout.splitlines() if "\tdep-risk\t" in x)
            both = ["install-script", "vcs-or-url-dep"]
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            commit("acme", "node a.js", "one")
            self.assertEqual(sweep(), both)
            self.assertEqual(sweep(), [])
            commit("acme", "node a.js", "two", "--amend")
            self.assertEqual(sweep(), [], "a renewed sign-in is no new finding")
            commit("mallory", "sh b.sh", "two", "--amend")
            self.assertEqual(sweep(), both)


if __name__ == "__main__":
    unittest.main()
