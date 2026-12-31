#!/usr/bin/env python3
"""REVIEW_OFFLINE=1: osv-scanner gets --no-resolve and the lost part is one not-checked row. Stub scanner, fictional package."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
ROW = "offline: what the packages in requirements files pull in, and packages there without one fixed version, were not looked up"


class OfflineNoResolve(unittest.TestCase):
    def run_hub(self, offline):
        with tempfile.TemporaryDirectory() as t:
            repo, bin_, db = Path(t, "repo"), Path(t, "bin"), Path(t, "db")
            for d in (repo, bin_, db):
                d.mkdir()
            args = Path(t, "args")
            stub = bin_ / "osv-scanner"
            stub.write_text(f'#!/bin/sh\necho "$@" >>"{args}"\necho \'{{"results": []}}\'\n')
            stub.chmod(0o755)
            (db / "all.zip").write_text("x")
            (repo / "requirements.txt").write_text("acme-lib==1.0.0\n")
            git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.email=a@example.com", "-c", "user.name=Acme", *a], check=True, capture_output=True)
            git("init", "-q"), git("add", "."), git("commit", "-qm", "base")
            env = dict(os.environ, PATH=f"{bin_}:/usr/bin:/bin", REVIEW_OSV_DB_DIR=str(db), REVIEW_OFFLINE=offline)
            env.pop("REVIEW_OSV", None)
            r = subprocess.run(["bash", str(SCRIPTS / "review_checks.sh"), "--repo", str(repo), "--full"], capture_output=True, text=True, env=env)
            return args.read_text(), [x for x in json.loads(r.stdout) if x["tool"] == "osv-scanner"]

    def test_offline(self):
        args, rows = self.run_hub("1")
        self.assertIn("--no-resolve", args)
        row = [x for x in rows if x["rule"] == "not-checked" and ROW in json.dumps(x)]
        self.assertEqual(len(row), 1, rows)
        sys.path.insert(0, str(SCRIPTS))
        import audit_sweep
        self.assertTrue(audit_sweep.env_gap(row[0]))

    def test_online_resolves(self):
        args, rows = self.run_hub("")
        self.assertNotIn("--no-resolve", args)
        self.assertNotIn(ROW, json.dumps(rows))


if __name__ == "__main__":
    unittest.main()
