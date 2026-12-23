#!/usr/bin/env python3
"""surface_check.py `deps`: after install, npm's uncovered install-script report must be empty.

Hermetic: throwaway git repos in a temp dir and a stub `npm` first on PATH that prints canned
`npm install-scripts ls --json` output (the shape in npm's lib/utils/allow-scripts-cmd.js, v11.20.0). Nothing is installed.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SC = ROOT / ".claude/skills/agentic-delivery/scripts/surface_check.py"
BASE_ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
PENDING = {"allowScripts": [{"name": "engines-pkg", "changes": [{"key": "engines-pkg@5.0.1", "change": "pending"}]}]}
CLEAN = {"allowScripts": []}  # every install script approved or explicitly denied


class InstallScripts(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        base = Path(self.t.name).resolve()
        self.wt, self.stub = base / "wt", base / "stub"
        self.wt.mkdir()
        self.stub.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.wt / "package.json").write_text(json.dumps({"name": "app", "dependencies": {"zod": "^3.0.0"}}))
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.git("checkout", "-qb", "lane")
        (self.wt / "package.json").write_text(json.dumps({"name": "app", "dependencies": {"zod": "^4.0.0"}}))
        (self.wt / "node_modules" / "zod").mkdir(parents=True)
        (self.wt / "node_modules" / "zod" / "package.json").write_text(json.dumps({"name": "zod", "version": "4.0.0"}))
        self.git("commit", "-qam", "bump")

    def tearDown(self):
        self.t.cleanup()

    def git(self, *a):
        subprocess.run(["git", "-C", str(self.wt), *a], check=True, capture_output=True, env=BASE_ENV)

    def npm(self, body):
        p = self.stub / "npm"
        p.write_text("#!/bin/sh\n" + body)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)

    def deps(self, path=None):
        env = {**BASE_ENV, "PATH": path or f"{self.stub}{os.pathsep}{BASE_ENV['PATH']}"}
        r = subprocess.run([sys.executable, str(SC), "deps", "--repo", str(self.wt), "--base", "main"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
        return r.returncode, r.stdout

    def emit(self, doc):
        self.npm(f'[ "$1 $2 $3" = "install-scripts ls --json" ] || exit 1\necho \'{json.dumps(doc)}\'\n')

    def test_stale_pin_fails_and_names_the_package(self):
        self.emit(PENDING)
        rc, out = self.deps()
        self.assertEqual(rc, 1, out)
        self.assertIn("engines-pkg@5.0.1", out)

    def test_approved_or_denied_passes(self):
        self.emit(CLEAN)
        rc, out = self.deps()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("COULD-NOT-CHECK", out)

    def test_command_missing_passes_with_one_could_not_check_line(self):
        self.npm('echo "Unknown command: install-scripts" >&2\nexit 1\n')
        rc, out = self.deps()
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("COULD-NOT-CHECK"), 1, out)

    def test_one_dir_erroring_does_not_hide_another_dirs_pending_package(self):
        (self.wt / "sub").mkdir()
        (self.wt / "sub" / "package.json").write_text(json.dumps({"name": "sub"}))
        self.git("add", "-A")
        self.git("commit", "-qm", "sub")
        self.npm(f'case "$PWD" in */sub) exit 1;; esac\necho \'{json.dumps(PENDING)}\'\n')
        rc, out = self.deps()
        self.assertEqual(rc, 1, out)
        self.assertIn("engines-pkg@5.0.1", out)

    def test_pending_fail_still_carries_the_could_not_check_notes(self):
        (self.wt / "sub").mkdir()
        (self.wt / "sub" / "package.json").write_text(json.dumps({"name": "sub"}))
        self.git("add", "-A")
        self.git("commit", "-qm", "sub")
        self.npm(f'case "$PWD" in */sub) exit 1;; esac\necho \'{json.dumps(PENDING)}\'\n')
        self.assertIn("COULD-NOT-CHECK", self.deps()[1])

    def test_npm_absent_passes_with_could_not_check(self):
        only_git = self.stub / "gitonly"
        only_git.mkdir()
        (only_git / "git").symlink_to(shutil.which("git"))
        rc, out = self.deps(path=str(only_git))
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("COULD-NOT-CHECK"), 1, out)

    def test_non_json_stdout_passes_with_could_not_check(self):
        self.npm("echo 'No packages with unreviewed install scripts.'\n")
        rc, out = self.deps()
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("COULD-NOT-CHECK"), 1, out)

    def test_nonzero_exit_with_pending_json_still_fails(self):
        self.npm(f'echo \'{json.dumps(PENDING)}\'\nexit 1\n')
        rc, out = self.deps()
        self.assertEqual(rc, 1, out)
        self.assertIn("engines-pkg@5.0.1", out)

    def test_pnpm_project_never_calls_npm(self):
        (self.wt / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "pnpm")
        marker = self.stub / "called"
        self.npm(f'touch "{marker}"\n')
        self.deps()
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
