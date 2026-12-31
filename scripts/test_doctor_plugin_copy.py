#!/usr/bin/env python3
"""Tests: the doctor's "plugin copy" row, read from a fake `claude plugin list --json` on PATH."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import perun_doctor as pd  # noqa: E402

NEW = "1.10.0"


def entry(version=NEW, scope="user", enabled=True, name="perun@perun"):
    return {"id": name, "version": version, "scope": scope, "enabled": enabled}


class PluginCopy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        (self.home / ".claude").mkdir(parents=True)

    def row(self, answer, home_copy=None, path=None):
        """Run plugin_copy with a fake `claude` that prints `answer` and notes what it was given."""
        if answer is not None:
            (self.tmp / "answer").write_text(answer if isinstance(answer, str) else json.dumps(answer))
            fake = self.tmp / "claude"
            fake.write_text(f"#!/bin/sh\necho \"$* $HOME ${{CLAUDE_CONFIG_DIR-unset}} "
                            f"$CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC\" > '{self.tmp}/seen'\n/bin/cat '{self.tmp}/answer'\n")
            fake.chmod(0o755)
        if home_copy:
            v = self.home / ".claude/skills/deep-code-review/VERSION"
            v.parent.mkdir(parents=True, exist_ok=True)
            v.write_text(home_copy)
        env = {"PATH": path or str(self.tmp), "CLAUDE_CONFIG_DIR": "/elsewhere"}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("DCR_NO_PROBE", None)
            return pd.plugin_copy(self.home, NEW)

    def test_old_copy_warns_in_every_scope(self):
        status, detail = self.row([entry(), entry("1.9.0", "project")])
        self.assertEqual(status, "WARN")
        self.assertIn("1.9.0 (project)", detail)
        self.assertIn("claude plugin update perun@perun", detail)
        self.assertEqual((self.tmp / "seen").read_text().split(), ["plugin", "list", "--json", str(self.home), "unset", "1"])

    def test_current_copy_is_ok(self):
        self.assertEqual(self.row([entry()])[0], "OK")

    def test_plugin_on_beside_an_own_copy_lists_skills_twice(self):
        status, detail = self.row([entry()], home_copy=NEW)
        self.assertEqual(status, "INFO")
        self.assertIn("listed twice", detail)
        self.assertNotIn("twice", self.row([entry(enabled=False)], home_copy=NEW)[1])

    def test_unreadable_answer(self):
        for answer in ("garbage", {"a": 1}, [entry("x.y")], [1]):
            self.assertEqual(self.row(answer), ("INFO", "not read"), answer)

    def test_no_claude_or_no_entry_gives_no_row(self):
        self.assertIsNone(self.row(None, path=str(self.tmp)))
        self.assertIsNone(self.row([entry(name="other@perun")]))

    def test_home_without_a_config_folder_is_left_empty(self):
        (self.home / ".claude").rmdir()
        self.assertIsNone(self.row([entry()]))
        self.assertFalse((self.tmp / "seen").exists())
        self.assertEqual(list(self.home.iterdir()), [])

    def test_never_fixable(self):
        self.assertNotIn("plugin copy", pd.FIXABLE)


if __name__ == "__main__":
    unittest.main()
