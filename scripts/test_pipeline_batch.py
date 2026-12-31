#!/usr/bin/env python3
"""`pipeline_profile.py batch`: a merge-batch size the measured failure rate cannot carry is flagged (#2208)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / ".claude/skills/agentic-delivery/scripts/pipeline_profile.py"


def run(*args):
    p = subprocess.run([sys.executable, str(TOOL), "batch", *args], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


rc, out = run("--size", "8", "--red", "13", "--changes", "100")
assert rc == 1 and "FLAG" in out and "33% clean" in out and "at most 2" in out and "full selected scope" in out, out
# control: a supported size stays silent
rc, out = run("--size", "2", "--red", "13", "--changes", "100")
assert rc == 0 and "FLAG" not in out, out
# at or below 3% the shift-left advice is not printed
rc, out = run("--size", "11", "--red", "3", "--changes", "100")
assert rc == 0 and "full selected scope" not in out, out
# nothing measured supports no size; impossible counts are an input error
rc, out = run("--size", "4", "--red", "0", "--changes", "0")
assert rc == 1 and "unmeasured" in out, out
assert run("--size", "4", "--red", "5", "--changes", "3")[0] == 2
assert run("--size", "4", "--red", "0", "--changes", "50")[0] == 0
rc, out = run("--size", "4", "--red", "7", "--changes", "7")
assert rc == 1 and "at most 0" in out, out
rule = (ROOT / ".claude/skills/agentic-delivery/references/pipeline-optimizer.md").read_text()
assert "pipeline_profile.py batch" in rule and "70%" in rule and "past the cut" in rule
print("test_pipeline_batch: OK")
