#!/usr/bin/env python3
"""Tests for the PreCompact request (handoff_inject.py --compact) and its hook line. Stdlib only; installs need jq."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".claude/skills/agentic-delivery"
SCRIPT = SKILL / "scripts/handoff_inject.py"
TEMPLATE = SKILL / "templates/operating-layer.settings.json"
sys.path.insert(0, str(SKILL / "scripts"))
from handoff_inject import COMPACT_REQUEST, SUMMARY_MAX  # noqa: E402

LINE = 'handoff_inject.py\\" --compact'


def template_command():
    """The one PreCompact command of the operating-layer template."""
    (entry,) = json.loads(TEMPLATE.read_text())["hooks"]["PreCompact"]
    assert "matcher" not in entry
    (hook,) = entry["hooks"]
    return hook["command"]


class CompactRequest(unittest.TestCase):
    """Runs the hook as the host does: JSON on stdin, project directory in the environment."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if k != "PERUN_POLICY"}
        self.env.update(CLAUDE_PROJECT_DIR=tmp.name, HOME=tmp.name, CLAUDE_CONFIG_DIR=str(self.dir / "config"),
                        DCR_NO_PROBE="1")

    def run_hook(self, stdin='{"trigger": "auto", "custom_instructions": null}', script=SCRIPT):
        r = subprocess.run([sys.executable, str(script), "--compact"], input=stdin, capture_output=True, text=True,
                           env=self.env, cwd=self.dir, timeout=30)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def policy(self, text):
        (self.dir / ".perun").mkdir(exist_ok=True)
        (self.dir / ".perun/policy.json").write_text(text)

    def request(self, limit=SUMMARY_MAX):
        return COMPACT_REQUEST.format(limit=limit) + "\n"

    def test_prints_the_request_with_the_limit(self):
        for data in ({}, {"custom_instructions": None}, {"custom_instructions": " \n"}, {"agent_id": "a1"}):
            self.assertEqual(self.run_hook(json.dumps(data)), self.request(), data)
        self.policy('{"compact_summary_max": 5000}')
        self.assertEqual(self.run_hook(), self.request(5000))
        self.policy('{"compact_summary_max": 0}')
        self.assertEqual(self.run_hook(), "")

    def test_silent_after_the_persons_own_words(self):
        self.assertEqual(self.run_hook('{"custom_instructions": "keep the plan"}'), "")

    def test_policy_off_is_silent_and_on_prints(self):
        self.policy('{"auto_compact": "off"}')
        self.assertEqual(self.run_hook(), "")
        self.policy('{"auto_compact": "on"}')
        self.assertTrue(self.run_hook())

    def test_silent_on_unreadable_input_or_policy(self):
        for stdin in ("", "not json", "[1]"):
            self.assertEqual(self.run_hook(stdin), "", stdin)
        self.policy("{broken")
        self.assertEqual(self.run_hook(), "")

    def test_works_without_the_policy_module(self):
        alone = self.dir / "handoff_inject.py"
        shutil.copy(SCRIPT, alone)
        self.policy('{"auto_compact": "off"}')
        self.assertEqual(self.run_hook(script=alone), self.request())

    def test_missing_script_never_blocks_the_compaction(self):
        r = subprocess.run(["sh", "-c", template_command()], input="{}", capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    @unittest.skipUnless(shutil.which("jq"), "jq missing")
    def test_line_is_there_once_after_two_installs_and_gone_after_uninstall(self):
        project = self.dir / "project"
        (project / ".claude").mkdir(parents=True)
        settings = project / ".claude/settings.local.json"
        own = {"type": "command", "command": "echo own"}
        settings.write_text(json.dumps({"hooks": {"PreCompact": [{"hooks": [own]}]}}))
        for _ in range(2):
            subprocess.run(["bash", str(ROOT / "install.sh"), "--with-delivery", "--apply-operating-layer",
                            str(project)], capture_output=True, env=self.env, check=True, timeout=300)
        self.assertEqual(settings.read_text().count(LINE), 1)
        hooks = [h for e in json.loads(settings.read_text())["hooks"]["PreCompact"] for h in e["hooks"]]
        self.assertEqual((len(hooks), hooks.count(own)), (2, 1))
        subprocess.run([sys.executable, str(ROOT / "scripts/perun_uninstall.py"), str(project), "--apply"],
                       capture_output=True, env=self.env, check=True, timeout=120)
        self.assertNotIn(LINE, settings.read_text())
        self.assertIn("echo own", settings.read_text())

    def test_the_text_stands_only_once_in_the_repository(self):
        files = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                               capture_output=True, text=True, check=True).stdout.split("\0")
        found = [f for f in files if f and (ROOT / f).is_file()
                 and COMPACT_REQUEST[-200:].encode() in (ROOT / f).read_bytes()]
        self.assertEqual(found, [str(SCRIPT.relative_to(ROOT))])


if __name__ == "__main__":
    unittest.main()
