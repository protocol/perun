#!/usr/bin/env python3
"""Test: route_auth_map.py lists no route in Perun's own skill files, which an install puts into the user's project."""
import os, subprocess, sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills")
MAP = os.path.join(SKILLS, "deep-code-review", "scripts", "route_auth_map.py")
r = subprocess.run([sys.executable, "-I", MAP, "--all", SKILLS], capture_output=True, text=True)
assert r.returncode == 0 and not r.stdout and "; 0 routes;" in r.stderr, r.stdout + r.stderr
print("ok - 1 check")
