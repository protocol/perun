#!/usr/bin/env python3
"""repeat_poll_guard: one advice line when the main session waits in the foreground. Offline; cache dir is a temp dir."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
S = ROOT / ".claude" / "skills" / "agentic-delivery"


class ForegroundWait(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.cache = td.name

    def say(self, cmd, sid="s1", env=None, top=None, **tool):
        data = {"tool_name": "Bash", "session_id": sid, "tool_input": {"command": cmd, **tool}, **(top or {})}
        e = {k: v for k, v in os.environ.items() if k != "PERUN_ROLE"}
        e.update({"XDG_CACHE_HOME": self.cache, **(env or {})})
        r = subprocess.run([sys.executable, "-I", str(S / "scripts" / "repeat_poll_guard.py")], input=json.dumps(data),
                           capture_output=True, text=True, env=e)
        self.assertEqual(r.returncode, 0, r.stderr)
        if not r.stdout:
            return ""
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", out)  # advice only, never a refusal
        return out["additionalContext"]

    def test_each_kind_once_per_session(self):
        for kind, cmd in (("sleep", "sleep 90"), ("watch", "cd x && gh run watch 12"), ("checks", "gh pr checks 3 --watch"),
                          ("loop", "while ! test -f done; do sleep 5; done"), ("tail", "tail -f build.log")):
            self.assertIn("run_in_background", self.say(cmd, sid=kind), cmd)
            self.assertEqual(self.say(cmd, sid=kind), "", cmd)
        self.assertTrue(self.say("sleep 2m"))  # s1: a first sleep
        self.assertTrue(self.say("tail -F a.log"))  # another kind in the same session
        self.assertEqual(self.say("sleep 300; gh pr view 1"), "")

    def test_controls_stay_silent(self):
        for cmd in ("sleep 30", "sleep 90 &", "nohup sleep 600 >log 2>&1 & disown", "gh pr checks 3", "tail -n 5 a.log",
                    "git commit -m 'sleep 90; tail -f'", "while read -r f; do echo \"$f\"; done <list",
                    "(while true; do sleep 9; done) >log 2>&1 &"):
            self.assertEqual(self.say(cmd), "", cmd)
        self.assertEqual(self.say("sleep 90", run_in_background=True), "")
        self.assertEqual(self.say("sleep 90", top={"agent_id": "a1"}), "")  # a helper waits in the foreground
        self.assertEqual(self.say("sleep 90", env={"PERUN_ROLE": "off"}), "")
        self.assertTrue(self.say("sleep 90"))  # none of the above used up the one advice

    def test_the_two_rules_name_each_other(self):
        self.assertIn("repeat_poll_guard.py", (S / "references" / "verification-handback.md").read_text())
        self.assertIn("verification-handback.md", (S / "scripts" / "repeat_poll_guard.py").read_text())


if __name__ == "__main__":
    unittest.main()
