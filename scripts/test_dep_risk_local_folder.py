#!/usr/bin/env python3
"""Tests: dep_risk.py is silent on a file:/link: spec only for a same-named folder inside the project that runs nothing on install."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/dep_risk.py"


class LocalFolder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        self.outside = Path(tmp.name) / "outside"
        self.pkg(self.outside, "lib")

    def pkg(self, folder, name, **more):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "package.json").write_text(json.dumps({"name": name, **more}))

    def reported(self, spec, name="lib"):
        """True when the manifest app/package.json naming `name` as `spec` gives a vcs-or-url-dep row."""
        self.pkg(self.root / "app", "app", dependencies={name: spec})
        out = subprocess.run([sys.executable, str(SCRIPT), "--base", "HEAD"], cwd=self.root, input="app/package.json\n",
                             capture_output=True, text=True, check=True).stdout
        return "vcs-or-url-dep" in out

    def test_folder_inside_is_silent(self):
        self.pkg(self.root / "lib", "lib", scripts={"test": "x", "build": "y"})
        for spec in ("file:../lib", "link:../lib"):
            self.assertFalse(self.reported(spec), spec)

    def test_leaving_the_project_reports(self):
        self.assertTrue(self.reported("file:../../outside"))
        self.pkg(self.root / "app", "app")
        (self.root / "lib").symlink_to(self.outside, target_is_directory=True)
        self.assertTrue(self.reported("file:../lib"), "symlink that leaves the project")

    def test_archive_missing_and_other_name_report(self):
        self.pkg(self.root / "other", "not-lib")
        (self.root / "lib.tgz").write_bytes(b"x")
        for spec in ("file:../lib.tgz", "file:../nothing", "file:../other", "../lib", "github:a/b"):
            self.assertTrue(self.reported(spec), spec)

    def test_install_scripts_report(self):
        for key in ("preinstall", "install", "postinstall", "prepare"):
            self.pkg(self.root / "lib", "lib", scripts={key: "node x.js"})
            self.assertTrue(self.reported("file:../lib"), key)
        self.pkg(self.root / "lib", "lib")
        (self.root / "lib" / "binding.gyp").write_text("{}")
        self.assertTrue(self.reported("file:../lib"), "binding.gyp builds on install")


if __name__ == "__main__":
    unittest.main()
