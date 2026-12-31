#!/usr/bin/env python3
"""zsh_refused_note.py speaks on a search zsh refused and stays silent on the controls (#2803). Offline."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude/skills/agentic-delivery/scripts/zsh_refused_note.py"
TEMPLATE = ROOT / ".claude/skills/agentic-delivery/templates/operating-layer.settings.json"
REFUSED = "(eval):1: no matches found: --include=*.js"


def said(command, stdout="", stderr="", raw=None):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "tool_response": {"stdout": stdout, "stderr": stderr}}
    r = subprocess.run([sys.executable, str(HOOK)], input=raw if raw is not None else json.dumps(payload),
                       text=True, capture_output=True, check=False)
    assert r.returncode == 0 and not r.stderr, r
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""


search = 'grep -rn readToken --include=*.js src || echo "no callers"'
assert "zsh refused `--include=*.js`" in said(search, "no callers\n", REFUSED)
count = 'n=$(grep -rln readToken --include=*.js src | wc -l); echo "callers: $n"'
assert "never ran" in said(count, f"{REFUSED}\ncallers: 0\n")
assert said("ls /tmp/x/*.md | head", "zsh:3: no matches found: /tmp/x/*.md")
assert said("grep -rn readToken --include='*.js' src", "src/a.js:1:const token = readToken()") == ""
assert said("grep -rn nothing --include='*.js' src") == ""
assert said("tail build.log", REFUSED) == ""
assert said("x", raw="not json") == "" and said("x", raw="[]") == ""
wired = [h["command"] for e in json.loads(TEMPLATE.read_text())["hooks"]["PostToolUse"] for h in e["hooks"]]
assert not any("zsh_refused_note.py" in c for c in wired), "a second process per Bash call"
assert any("lane_cap.py" in c for c in wired), "not wired in the operating layer"
payload = {"tool_name": "Bash", "tool_input": {"command": search}, "tool_response": {"stdout": REFUSED}}
cap = subprocess.run([sys.executable, str(HOOK.parent / "lane_cap.py")], input=json.dumps(payload), capture_output=True, text=True)
assert cap.returncode == 0 and "zsh refused" in cap.stdout, f"lane_cap does not carry the note: {cap.stdout!r}"
print("Tests: 8/8")
