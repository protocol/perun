#!/usr/bin/env python3
"""Tests: a project with its own `approvals` feature can work; a command that says `perun` too stays refused.

The commands are only text handed to the hook; nothing is executed.
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/bypass_guard.py"


def rc(cmd, cwd="/work/shop"):
    """Exit code of the hook for `cmd` typed in a session that stands in `cwd`."""
    msg = json.dumps({"tool_name": "Bash", "cwd": cwd, "tool_input": {"command": cmd}})
    return subprocess.run([sys.executable, str(HOOK)], input=msg, text=True, capture_output=True, env={"PATH": os.environ["PATH"]}, timeout=10).returncode


class OwnFeature(unittest.TestCase):
    def test_everyday_commands_pass(self):
        for c in ["git add src/approvals/index.ts", "npm test -- approvals", "mkdir -p src/approvals", "npx eslint src/approvals > out.txt",
                  "git commit -m 'Add the approvals page'", "sed -i '' 's/a/b/' src/approvals/list.tsx", "touch approvals/x",
                  "gh pr create --title 'Approvals page' --body-file b.md", "cd src/approvals && npm test",
                  "git add app/[id]/approvals/page.tsx", "cd app/[id] && touch approvals/page.tsx", 'cd "$ROOT" && npm test -- approvals',
                  'curl -s "$BASE_URL/approvals"', 'cd "$ROOT" && git add approvals/list.ts', "npx eslint src/*/approvals", "touch app/[user-id]/approvals/page.tsx",
                  "cat <<'EOF' > src/api.ts\nfetch(`${API}/approvals/${id}`)\nEOF", "git commit -m 'Approvals: show pricePerUnit'",
                  "cd /home/jane/.cache/perun-wt/shop/lane-1 && git add src/approvals/index.ts",
                  "echo '" + "x1," * 20_000 + "' > src/approvals/a.json",  # 60 kB without a space: rc() stops after 10 s
                  "cat <<'EOF' > src/approvals/note.md\nIt doesn't close by itself.\nEOF"]:
            self.assertEqual(rc(c), 0, c)

    def test_perun_folder_stays_refused(self):
        for c in ["touch .perun/approvals/x", "cd .perun && touch approvals/x", "D=.perun; touch $D/approvals/x",
                  "touch .peru''n/approvals/x", "echo 'unterminated .perun/approvals", "bash -c 'touch .perun/approvals/x'",
                  "touch /home/jane/.cache/perun-wt/shop/lane-1/.perun/approvals/x"]:
            self.assertEqual(rc(c), 2, c)

    def test_two_switches_of_other_tools_stay_refused(self):
        for c in ["codex exec --dangerously-bypass-approvals-and-sandbox 'fix the tests'", "sed -i '' 's/a/b/' .claude/approvals.yml"]:
            self.assertEqual(rc(c), 2, c)
        self.assertEqual(rc("cat .claude/approvals.yml"), 0)

    def test_a_session_inside_the_folder(self):
        self.assertEqual(rc("touch approvals/x", "/work/shop/.perun"), 2)
        self.assertEqual(rc("bash -c 'touch approvals/x'", "/work/shop/.perun/tmp"), 2)
        self.assertEqual(rc("touch approvals/x", "C:\\work\\shop\\.perun"), 2)
        self.assertEqual(rc("cat approvals/x", "/work/shop/.perun"), 0)

    def test_no_folder_given(self):
        self.assertEqual(rc("touch approvals/x", None), 0)


if __name__ == "__main__":
    unittest.main()
