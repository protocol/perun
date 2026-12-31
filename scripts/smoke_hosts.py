#!/usr/bin/env python3
"""Smoke test on real hosts: does each AI coding tool on PATH list the skills install.sh wrote for it? (#1568)

Usage: python3 scripts/smoke_hosts.py. For each host in HOSTS: a throwaway home folder and git project, install.sh into
the project, then the host's own offline listing. No sign-in and no model call: Codex prints the prompt it would send, and
Claude Code, pointed at a closed local port, prints its start record before any request. A host not on PATH is "not run".
Exit 1 when a host that ran misses an installed skill, else 0. Writes only below a temporary folder, which it removes.
A new host belongs in HOSTS only with a listing that needs neither a sign-in nor a model call.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ["--with-delivery", "--no-operating-layer", "--no-auto-update"]  # skills only: no hook runs during the check


def codex_skills(text, project):
    """Names of the skills in `codex debug prompt-input` output whose file lies in `project` (a copy elsewhere does not count)."""
    where = re.escape(str(project))
    return set(re.findall(r"- ([\w:-]+): (?:(?!\\n).)*?\(file: " + where + r"/", text))


def claude_skills(text, project):
    """Names in the "skills" list of Claude Code's start record (stream-json), or an empty set without one."""
    for line in text.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and record.get("subtype") == "init":
            return set(record.get("skills") or [])
    return set()


# name: (arguments, skill folder the host reads, parser)
HOSTS = {
    "claude": (["-p", "hi", "--output-format", "stream-json", "--verbose"], ".claude/skills", claude_skills),
    "codex": (["debug", "prompt-input", "hi"], ".agents/skills", codex_skills),
}


def listing(argv, cwd, env, first_line, timeout=60):
    """What the host prints: up to its first line when `first_line` (then it is stopped: it would retry the closed port),
    else everything. A host that says nothing within `timeout` seconds is stopped."""
    p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    timer = threading.Timer(timeout, p.kill)
    timer.start()
    try:
        return p.stdout.readline() if first_line else p.stdout.read()
    finally:
        timer.cancel()
        p.kill()
        p.communicate()


def smoke(name, tmp):
    """(ok, detail) for one host of HOSTS: ok is True, False, or None when it was not run."""
    args, folder, parse = HOSTS[name]
    exe = shutil.which(name)
    if not exe:
        return None, "not on PATH"
    home, project = tmp / name / "home", tmp / name / "project"
    (home / ".codex").mkdir(parents=True)
    project.mkdir()
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "LANG", "GIT_TEMPLATE_DIR") if k in os.environ}
    env.update(HOME=str(home), CODEX_HOME=str(home / ".codex"), XDG_CACHE_HOME=str(tmp / name / "cache"), DCR_NO_PROBE="1",
               ANTHROPIC_BASE_URL="http://127.0.0.1:9", ANTHROPIC_API_KEY="dummy", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    subprocess.run(["git", "init", "-q"], cwd=project, env=env, check=True)
    r = subprocess.run(["bash", str(ROOT / "install.sh"), *INSTALL, str(project)], env=env, capture_output=True, text=True)
    if r.returncode:
        return False, "install.sh failed: " + r.stderr.strip()[-300:]
    want = {p.parent.name for p in (project / folder).glob("*/SKILL.md")}
    got = parse(listing([exe, *args], project, env, name == "claude"), project)
    if not want or want - got:
        return False, "not listed: " + (", ".join(sorted(want - got)) or f"install wrote no skill to {folder}")
    version = subprocess.run([exe, "--version"], env=env, capture_output=True, text=True, timeout=30).stdout.strip()
    return True, f"{version}: lists all {len(want)} skills of {folder}"


def main():
    """Run every host and print one line each; 1 when any host that ran failed."""
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        for name in sorted(HOSTS):
            ok, detail = smoke(name, Path(d).resolve())
            bad += ok is False
            print(f"{'not run' if ok is None else 'ok' if ok else 'FAIL':8}{name:8}{detail}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
