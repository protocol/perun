#!/usr/bin/env python3
"""review_checks.sh leaves tsc out, listed as not run, when package.json lists dependencies and no node_modules exists; audit_sweep.py
takes that row as a gap no rescan closes (exit 0, commit stored) and org_audit_driver.py names the reason.

A stand-in tsc on a hermetic PATH. Run: python3 scripts/test_tsc_without_packages.py"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_secret_row_severity import SYS

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(SCRIPTS))
import org_audit_driver  # noqa: E402

TEXT = ("the npm packages are not installed, and without them its errors say little; ask the user before installing them: "
        "an install contacts the servers that the project names and can run its code")
TSC = """#!/bin/sh
echo "a.ts(1,1): error TS2307: Cannot find module 'left'."
exit 2
"""
DEPS = '{"name": "demo", "dependencies": {"left": "file:./left"}}\n'  # a local package: nothing to look up online


class Tsc(unittest.TestCase):
    def project(self, package, modules=False):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.t = t = Path(holder.name).resolve()
        for d in ("repo", "bin", "tmp"):
            (t / d).mkdir()
        for b in SYS:
            if p := shutil.which(b):
                (t / "bin" / b).symlink_to(p)
        (t / "bin/tsc").write_text(TSC)
        (t / "bin/tsc").chmod(0o755)
        (t / "repo/a.ts").write_text("import x from 'left'\n")
        (t / "repo/tsconfig.json").write_text("{}\n")
        (t / "repo/package.json").write_text(package)
        g = lambda *a: subprocess.run(["git", "-C", str(t / "repo"), "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", *a], check=True, capture_output=True, text=True, timeout=60).stdout.strip()
        g("init", "-q"), g("add", "-A"), g("commit", "-qm", "a")
        if modules:
            (t / "repo/node_modules").mkdir()
        self.head = g("rev-parse", "HEAD")
        self.env = {"PATH": f"{t}/bin", "HOME": str(t), "PERUN_HEAVY_DIR": str(t / "heavy"), "DCR_CACHE_ROOT": str(t / "nocache"), "DCR_USER_BIN": "", "TMPDIR": str(t / "tmp")}

    def tsc_rows(self):
        r = subprocess.run(["bash", str(SCRIPTS / "review_checks.sh"), "--repo", str(self.t / "repo"), "--full"], capture_output=True, text=True, env=self.env, timeout=300)
        return [(x["rule"], x["message"]) for x in json.loads(r.stdout) if x["tool"] == "tsc"]

    def test_without_packages_not_run_and_the_sweep_stores_the_commit(self):
        self.project(DEPS)
        self.assertEqual(self.tsc_rows(), [("not-checked", TEXT)])
        state = self.t / "s.json"
        for _ in range(2):
            r = subprocess.run([sys.executable, str(SCRIPTS / "audit_sweep.py"), "--state", str(state), "--local", str(self.t / "repo")],
                               capture_output=True, text=True, env=self.env, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.head, state.read_text())
        self.assertEqual(org_audit_driver.why([TEXT]), "npm packages not installed")

    def test_packages_there_or_none_listed_keeps_the_rows(self):
        for package, modules in ((DEPS, True), ('{"name": "demo"}\n', False)):
            self.project(package, modules)
            self.assertEqual([r for r, _ in self.tsc_rows()], ["TS2307"], (package, modules))


if __name__ == "__main__":
    unittest.main()
