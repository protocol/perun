#!/usr/bin/env python3
"""Tests: pipe_mask_guard.py flags gh state writes piped to a reader (#2675) and adds the read-back line; gh reads stay silent."""
import json
import os
import subprocess
import sys

G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "agentic-delivery", "scripts", "pipe_mask_guard.py")
FIRE = ["gh pr ready 1 2>&1 | tail -1", "gh issue create -t x | head", "for n in 1 2; do gh pr ready $n 2>&1 | tail -1; done",
        "gh pr edit 3 --add-label x | tail", "gh pr close 3 | tail", "gh issue comment 3 -b x | tail", "gh label create x | head",
        "gh label delete x | head", "gh api -X PUT repos/o/r/x | head", "gh api repos/o/r/x --method DELETE | tail",
        "gh api -XPATCH repos/o/r/x | head", "gh api -X POST repos/o/r/issues | head",
        "gh api -X PUT x -f q=graphql | tail", "gh api -X PUT repos/o/graphql-x | head"]
QUIET = ["gh pr view 1 | tail -1", "gh issue list | head", "gh pr diff 1 | head", "gh pr checks 1 | tail",
         "gh api graphql -f query=q | head", "gh api -X GET user -f per_page=1 | head", "gh api user | head",
         "set -o pipefail; gh pr ready 1 | tail", "gh pr ready 1 > log 2>&1; echo exit=$?"]


def run(c):
    p = subprocess.run([sys.executable, "-I", G], input=json.dumps({"tool_input": {"command": c}}), capture_output=True, text=True)
    return p.stdout


bad = [("FIRE", c) for c in FIRE if "additionalContext" not in run(c)] + [("QUIET", c) for c in QUIET if run(c)]
bad += [("NOREADBACK", c) for c in FIRE if "read the state back" not in run(c)]
bad += [("READBACK-ON-GATE", c) for c in ["pytest | tail", "gh pr merge 5 | tail"] if "read the state back" in run(c)]
for b in bad:
    print("miss:", b)
print("Tests: %d/%d" % (len(FIRE) * 2 + len(QUIET) + 2 - len(bad), len(FIRE) * 2 + len(QUIET) + 2))
sys.exit(1 if bad else 0)
