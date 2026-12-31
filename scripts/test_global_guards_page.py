#!/usr/bin/env python3
"""docs/owner-rules.md, "Guards for every project": the guard of each table row refuses or lets through its examples as the page says, so the page
cannot promise more than the guards do. The examples are only text for the guards; none of them is run."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".claude/skills/agentic-delivery"
ROWS = re.findall(r"^\| `(\w+_guard\.py)` \| (.+?) \| (.+?) \|$", (ROOT / "docs/owner-rules.md").read_text(encoding="utf-8").partition("## Guards for every project")[2], re.M)


def answer(guard, command, folder):
    """Exit status of the guard for a command in `folder`: 2 refuses, 0 lets through."""
    call = json.dumps({"tool_name": "Bash", "cwd": folder, "tool_input": {"command": command}})
    return subprocess.run([sys.executable, str(SKILL / "scripts" / guard)], input=call, capture_output=True, text=True, cwd=folder).returncode


class Page(unittest.TestCase):
    def test_examples(self):
        hooks = (SKILL / "templates/global-guards.settings.json").read_text(encoding="utf-8")
        self.assertEqual([r[0] for r in ROWS], list(dict.fromkeys(re.findall(r"\w+_guard\.py", hooks))))  # one row per hook that the option adds
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            banlist = Path(d, ".banlist.txt")
            banlist.write_text("Acme Capital\n")
            for guard, refused, passes in ROWS:
                for want, cell in ((2, refused), (0, passes)):
                    for command in re.findall(r"`([^`]+)`", cell):
                        with self.subTest(guard=guard, command=command):
                            self.assertEqual(answer(guard, command, d), want)
            banlist.unlink()
            for command in re.findall(r"`([^`]+)`", ROWS[2][1]):
                self.assertEqual(answer("privacy_guard.py", command, d), 0, "without a banlist: " + command)


if __name__ == "__main__":
    unittest.main()
