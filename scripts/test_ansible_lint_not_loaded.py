#!/usr/bin/env python3
"""Tests: a playbook that ansible-lint cannot load on this computer (a role, module or file is missing) is one not-checked
row without local paths, a real syntax error stays a finding, and a sweep does not wait for a rescan. Stand-in; no network."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(SCRIPTS))
import audit_sweep

# rule and text as ansible-lint 26.11.0 gives them
RESULTS = (("role.yml", "syntax-check[specific]", "The role 'acme.hardening' was not found in: /home/jane/repo/roles:/home/jane/.ansible/roles"),
           ("module.yml", "syntax-check[unknown-module]", "couldn't resolve module/action 'acme.tools.deploy'. This often indicates a misspelling"),
           ("crash.yml", "internal-error", "ansible-playbook [core 2.22.0]\n  config file = None\n  configured module search path = ['/home/jane/.ansible/plugins/modules']"),
           ("real.yml", "syntax-check[specific]", "conflicting action statements: shell, copy"),
           ("real.yml", "no-changed-when", "Task/Handler: shell echo"))


def scan(t):
    """Rows of ansible-lint from a --full scan of a project whose stand-in tool prints RESULTS."""
    repo, tool = t / "repo", t / "bin/ansible-lint"
    (repo / "playbooks").mkdir(parents=True), tool.parent.mkdir()
    for f, _, _ in RESULTS:
        (repo / "playbooks" / f).write_text("- hosts: all\n  tasks: []\n")
    sarif = {"runs": [{"results": [{"ruleId": r, "message": {"text": m}, "locations": [{"physicalLocation": {"artifactLocation": {"uri": f"playbooks/{f}"}, "region": {"startLine": 3}}}]} for f, r, m in RESULTS]}]}
    tool.write_text(f"#!/bin/sh\ncat <<'EOF'\n{json.dumps(sarif)}\nEOF\nexit 2\n")
    tool.chmod(0o755)
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "files"]):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=repo, check=True)
    env = {"PATH": f"{tool.parent}:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(t), "TMPDIR": str(t), "DCR_USER_BIN": "", "PERUN_HEAVY_DIR": str(t / "heavy"),
           "REVIEW_SEMGREP_REGISTRY": "0", "HTTP_PROXY": "http://127.0.0.1:0", "HTTPS_PROXY": "http://127.0.0.1:0"}
    r = subprocess.run(["bash", str(SCRIPTS / "review_checks.sh"), "--full"], cwd=repo, env=env, capture_output=True, text=True, timeout=110)
    return [x for x in json.loads(r.stdout) if x["tool"] == "ansible-lint"]


with tempfile.TemporaryDirectory() as d:
    rows = scan(Path(d))
gaps = [x for x in rows if x["rule"] == "not-checked"]
assert sorted(x["file"] for x in gaps) == ["playbooks/crash.yml", "playbooks/module.yml", "playbooks/role.yml"], rows
assert {x["message"] for x in gaps} == {audit_sweep.UNLOADED} and {x["line"] for x in gaps} == {3}, gaps
assert sorted(x["rule"] for x in rows if x not in gaps) == ["no-changed-when", "syntax-check[specific]"], rows
assert "jane" not in json.dumps(rows), rows
print("ok")
