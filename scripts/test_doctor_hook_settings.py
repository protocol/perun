#!/usr/bin/env python3
"""The doctor's "hook settings" row: an empty file and a file with a byte order mark are fine; a broken file fails only
where hooks stand in it (or in the shared settings.json). Run: python3 scripts/test_doctor_hook_settings.py"""
import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import perun_doctor

HOOKS = '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 gone.py"}]}]}}'


class HookSettings(unittest.TestCase):
    def row(self, name, data):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"HOME": t + "/home", "DCR_NO_PROBE": "1"}):
            repo = Path(t, "proj")
            (repo / ".claude").mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / ".claude" / name).write_bytes(data)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                perun_doctor.main([str(repo), "--home", t + "/home"])
        return "\n".join(l for l in out.getvalue().splitlines() if l[6:].startswith(("hook settings", "hook files exist")))

    def test_empty_file_is_empty_settings(self):
        self.assertNotIn("hook settings", self.row("settings.json", b""))

    def test_byte_order_mark_is_read(self):
        got = self.row("settings.json", b"\xef\xbb\xbf" + HOOKS.encode())
        self.assertNotIn("hook settings", got)
        self.assertIn("missing: gone.py", got)

    def test_broken_files(self):
        self.assertIn("FAIL  hook settings", self.row("settings.json", b"{not json"))
        self.assertIn("FAIL  hook settings", self.row("settings.local.json", HOOKS[:-1].encode()))
        self.assertIn("WARN  hook settings", self.row("settings.local.json", b'{"model": '))


if __name__ == "__main__":
    unittest.main()
