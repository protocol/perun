#!/usr/bin/env python3
"""scripts/smoke_hosts.py with made-up `claude` and `codex` programs on PATH: a host that lists the installed skills passes,
one that misses a skill or reads another folder fails, and an absent one is "not run". No real host is started."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAKE = """#!{py}
import json, os, pathlib, sys
if "--version" in sys.argv:
    sys.exit(print("fake 1.0") or 0)
codex = "debug" in sys.argv
folder = pathlib.Path(os.getcwd()) / (".agents/skills" if codex else ".claude/skills")
names = sorted(p.parent.name for p in folder.glob("*/SKILL.md"))[{skip}:]
if codex:
    print(json.dumps("".join(f"- {{n}}: Use when (x) applies. (file: {{folder}}/{{n}}/SKILL.md)\\n" for n in names)))
else:
    print(json.dumps({{"type": "system", "subtype": "init", "skills": names}}))
"""


class SmokeHosts(unittest.TestCase):
    def run_smoke(self, **hosts):
        with tempfile.TemporaryDirectory() as d:
            for name, skip in hosts.items():
                exe = Path(d, name)
                exe.write_text(FAKE.format(py=sys.executable, skip=skip))
                exe.chmod(0o755)
            env = {**os.environ, "PATH": os.pathsep.join([d, "/usr/bin", "/bin"])}
            return subprocess.run([sys.executable, str(ROOT / "scripts/smoke_hosts.py")], capture_output=True, text=True, env=env)

    def test_listing_hosts_pass(self):
        p = self.run_smoke(claude=0, codex=0)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"ok +claude +fake 1\.0: lists all 2 skills")
        self.assertRegex(p.stdout, r"ok +codex +fake 1\.0: lists all 2 skills")

    def test_missing_skill_fails_and_absent_host_is_not_run(self):
        p = self.run_smoke(codex=1)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"FAIL +codex +not listed: \S")
        self.assertRegex(p.stdout, r"not run +claude +not on PATH")


if __name__ == "__main__":
    unittest.main()
