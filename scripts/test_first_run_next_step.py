#!/usr/bin/env python3
"""A new user's first run: the permission list is on request, advice exits 0, a broken install exits 1,
and the sandbox probe names the check that failed. Run: python3 scripts/test_first_run_next_step.py"""
import contextlib
import importlib.util
import io
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import perun_doctor  # noqa: E402

_spec = importlib.util.spec_from_file_location("sp", ROOT / ".claude/skills/agentic-delivery/scripts/sandbox_probe.py")
probe_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe_mod)


class FirstRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.repo = Path(tmp.name, "home"), Path(tmp.name, "proj")
        self.home.mkdir()
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "DCR_NO_PROBE": "1"})
        env.start()
        self.addCleanup(env.stop)

    def install(self):
        p = subprocess.run(["bash", str(ROOT / "install.sh"), str(self.repo)], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def doctor(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = perun_doctor.main([str(self.repo), "--home", str(self.home), *args])
        return code, out.getvalue()

    def test_permission_list_only_on_request(self):
        for text in (self.install(), self.doctor()[1]):
            self.assertNotIn('"permissions"', text)
            self.assertIn("To see which permissions", text)
        self.assertIn('"permissions"', self.doctor("--advice")[1])

    def test_install_hint_survives_a_folder_with_a_space(self):
        self.repo = self.repo.with_name("my proj")
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        line = next(l for l in self.install().splitlines() if "which permissions" in l)
        command = shlex.split(line.split("): ", 1)[1])
        self.assertEqual((command[0], command[2:]), ("python3", [str(self.repo)]), line)

    def test_advice_exits_zero_and_says_so(self):
        self.install()
        with mock.patch.object(perun_doctor, "shadowed_skills", return_value=("WARN", "stub advice")):
            code, text = self.doctor()
        self.assertIn("WARN  stale local skills", text)
        self.assertEqual(code, 0, text)
        self.assertIn("advice only", text.splitlines()[0])

    def broken(self):
        code, text = self.doctor()
        self.assertEqual(code, 1, text)
        self.assertIn("broken", text.splitlines()[0])
        return text

    def test_missing_skill_folder_is_broken(self):
        self.install()
        (self.repo / ".claude/skills/deep-code-review").rename(self.repo / "moved-away")
        self.assertIn("FAIL  installed version", self.broken())

    def test_unreadable_hook_settings_are_broken(self):
        self.install()
        (self.repo / ".claude/settings.json").write_text("{not json")
        self.assertIn("FAIL  hook settings", self.broken())

    @unittest.skipIf(getattr(os, "geteuid", lambda: 1)() == 0, "root reads every file")
    def test_unreadable_hook_file_is_broken(self):
        self.install()
        hook = self.repo / "guard.py"
        hook.write_text("")
        hook.chmod(0)
        (self.repo / ".claude/settings.json").write_text(
            '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 guard.py"}]}]}}')
        self.assertIn("FAIL  hook files exist", self.broken())

    def test_probe_names_the_failed_check(self):
        def blocked():
            raise OSError("blocked")
        lines, bad = probe_mod.probe([("network", blocked, "HTTPS is blocked", "allow it"),
                                      ("git", lambda: None, "c", "f")], [])
        self.assertEqual(bad, 1)
        self.assertIn("network (HTTPS is blocked)", lines[-1])


if __name__ == "__main__":
    unittest.main()
