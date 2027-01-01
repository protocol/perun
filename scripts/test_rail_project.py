#!/usr/bin/env python3
"""rail_log.py takes value_line.py only from a skill's own scripts folder, never from a look-alike path elsewhere."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

RAIL = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/rail_log.py"
CODE = "import sys; sys.path.insert(0, sys.argv[1]); import rail_log; print(repr(rail_log._project()))"


def project(root, at, skill):
    """_project() of a rail_log.py copied to root/at, with a planted value_line.py where its relative path leads."""
    here = root / at
    planted = here.parent.parent / "deep-code-review/scripts"
    for d in (here, planted):
        d.mkdir(parents=True)
    shutil.copy(RAIL, here / "rail_log.py")
    if skill:
        (here.parent / "SKILL.md").write_text("x")
    (planted / "value_line.py").write_text("def project(repo):\n    return 'planted'\n")
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(root), PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-I", "-c", CODE, str(here)], capture_output=True, text=True, env=env, check=True).stdout.strip()


with tempfile.TemporaryDirectory() as d:
    assert project(Path(d) / "a", "skills/agentic-delivery/scripts", True) == "' planted'"
    assert project(Path(d) / "b", "home/.claude/hooks", False) == "''"
    assert project(Path(d) / "c", "home/keep/scripts", False) == "''"
print("test_rail_project: ok")
