#!/usr/bin/env python3
"""Completeness tripwire for scripts/always_loaded_bytes.py: every always-on source of a plugin install is either
measured there or proven silent here. Fails when a new agent, plugin hook or SessionStart/UserPromptSubmit hook
appears without being measured. Offline; runs three hooks in a temp dir with a throwaway HOME."""
import ast
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, ".claude/skills/agentic-delivery/scripts")
TEMPLATE = os.path.join(ROOT, ".claude/skills/agentic-delivery/templates/operating-layer.settings.json")
sys.path.insert(0, HERE)
import always_loaded_bytes as alb  # noqa: E402

# Silent in a clean session (print only when their condition fires): run below. Network hooks: not run.
SILENT_RUN = ("context_nudge.py", "ceo_altitude_guard.py", "outcome_claim_guard.py")
SILENT_NETWORK = ("landing_watchdog.py", "perun_auto_update.py")
# Owner rule (docs/owner-rules.md): prints one short cap line on every prompt, by design; bounded here.
PROMPT_LINE = "reply_cap.py"


def script_name(command):
    """Basename of the script a hook command runs: first arg after the interpreter, past leading VAR=value words."""
    words = shlex.split(command)
    while words and re.match(r"[A-Za-z_]\w*=", words[0]):
        words.pop(0)
    return os.path.basename(words[1])


def hook_names(event, template=TEMPLATE):
    with open(template, encoding="utf-8") as f:
        groups = json.load(f)["hooks"][event]
    return {script_name(h["command"]) for g in groups for h in g["hooks"]}


def default_path_sources(root):
    """Files a plugin install auto-loads from default paths even when plugin.json does not name them."""
    found = ("agents", ".claude/agents", "hooks/hooks.json", ".mcp.json")
    return [p for p in found if os.path.exists(os.path.join(root, p))]


def stdout_writers(source):
    """Names of the functions (or <module>) in `source` that call print() or touch sys.stdout."""
    found = set()

    def walk(node, owner):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = node.name
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print") or (
                isinstance(node, ast.Attribute) and node.attr == "stdout" and getattr(node.value, "id", "") == "sys"):
            found.add(owner)
        for child in ast.iter_child_nodes(node):
            walk(child, owner)

    walk(ast.parse(source), "<module>")
    return found


def read_script(name):
    with open(os.path.join(SCRIPTS, name), encoding="utf-8") as f:
        return f.read()


class AlwaysLoadedSurface(unittest.TestCase):
    def test_plugin_install_adds_only_skills_commands_audit_gate_and_priorities_hook(self):
        with open(os.path.join(ROOT, ".claude-plugin/plugin.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual({"agents", "hooks", "commands", "mcpServers"} & set(manifest), set())
        self.assertEqual(default_path_sources(ROOT), ["hooks/hooks.json"])  # audit gate (prints on a violation) and priorities (below)

    def test_plugin_session_start_is_silent_and_starts_no_python_without_priorities(self):
        with open(os.path.join(ROOT, "hooks/hooks.json"), encoding="utf-8") as f:
            groups = json.load(f)["hooks"]["SessionStart"]
        self.assertEqual([(g["matcher"], len(g["hooks"])) for g in groups], [("startup|clear|compact", 1)])
        command = groups[0]["hooks"][0]["command"]
        with tempfile.TemporaryDirectory(prefix="priorities-hook-") as tmp:
            fake, ran = os.path.join(tmp, "python3"), os.path.join(tmp, "ran")
            with open(fake, "w") as f:
                f.write('#!/bin/sh\n: > "%s"\n' % ran)
            os.chmod(fake, 0o755)
            env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp, CLAUDE_PLUGIN_ROOT=ROOT,
                       PATH=tmp + os.pathsep + os.environ["PATH"])

            def run():
                return subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True,
                                      stdin=subprocess.DEVNULL, timeout=30)

            out = run()
            self.assertEqual((out.returncode, out.stdout, os.path.exists(ran)), (0, "", False))
            os.remove(fake)
            env["PATH"] = os.environ["PATH"]
            with open(os.path.join(tmp, "PRIORITIES.md"), "w") as f:
                f.write("1. #12 Fix checkout timeouts\n")
            out = run()
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("`Priorities: <", out.stdout)
            self.assertIn("1. #12 Fix checkout timeouts", out.stdout)
            os.mkdir(os.path.join(tmp, ".claude"))
            with open(os.path.join(tmp, ".claude", "handoff.md"), "w") as f:
                f.write("State: parser done.\n")
            self.assertNotIn("parser done", run().stdout)  # the list only
            env["CLAUDE_PLUGIN_ROOT"] = os.path.join(tmp, "gone")  # an update removed the folder of a running session
            out = run()
            self.assertEqual((out.returncode, out.stdout), (0, ""), out.stderr)
            env["CLAUDE_PLUGIN_ROOT"] = ROOT
            os.chmod(os.path.join(tmp, "PRIORITIES.md"), 0)
            out = run()
            self.assertEqual(out.returncode, 0, out.stderr)
            if not os.access(os.path.join(tmp, "PRIORITIES.md"), os.R_OK):  # root reads it anyway
                self.assertEqual((out.stdout, out.stderr), ("", ""))

    def test_default_path_sources_detects_auto_loaded_files(self):
        with tempfile.TemporaryDirectory(prefix="always-loaded-root-") as tmp:
            os.makedirs(os.path.join(tmp, "hooks"))
            for rel in ("hooks/hooks.json", ".mcp.json"):
                open(os.path.join(tmp, rel), "w").close()
            self.assertEqual(default_path_sources(tmp), ["hooks/hooks.json", ".mcp.json"])

    def test_script_name_handles_env_prefixed_and_unquoted_commands(self):
        cases = {
            'HOUSE_DEFAULTS_FILE="$D/house-defaults.md" python3 "$D/s/subagent_start_inject.py"': "subagent_start_inject.py",
            "python3 $D/s/plain.py || true": "plain.py",
            'python3 "$D/s/quoted.py" || true': "quoted.py",
        }
        for cmd, want in cases.items():
            self.assertEqual(script_name(cmd), want, cmd)
        self.assertIn("subagent_start_inject.py", hook_names("SubagentStart"))

    def test_every_session_start_hook_is_measured_or_silent(self):
        known = set(alb.HOOKS) | {"perun_auto_update.py"}  # auto-update prints nothing
        self.assertEqual(hook_names("SessionStart") - known, set())

    def test_stdout_writers_finds_print_and_sys_stdout(self):
        src = "print('x')\ndef a():\n    print('y')\ndef b():\n    sys.stdout.write('z')\ndef c():\n    return 1\n"
        self.assertEqual(stdout_writers(src), {"<module>", "a", "b"})

    def test_network_hooks_print_nothing_on_session_start(self):
        self.assertEqual(stdout_writers(read_script("perun_auto_update.py")), set())  # SessionStart hook, any path
        lw = read_script("landing_watchdog.py")
        self.assertEqual(stdout_writers(lw), {"check", "main"})  # check() is the CLI; main() prints only a hook line
        self.assertIn("not _event(data)", lw)  # _line returns None unless the event is answerable ...
        self.assertNotIn("SessionStart", lw)  # ... and SessionStart never is
        self.assertNotIn("landing_watchdog.py", hook_names("SessionStart"))

    def test_every_user_prompt_hook_is_proven_silent(self):
        self.assertEqual(hook_names("UserPromptSubmit") - set(SILENT_RUN) - set(SILENT_NETWORK) - {PROMPT_LINE}, set())
        payload = json.dumps({"prompt": "list the files", "session_id": "s"})
        with tempfile.TemporaryDirectory(prefix="always-loaded-ups-") as tmp:
            env = {"PATH": os.environ.get("PATH", ""), "HOME": tmp, "CLAUDE_PROJECT_DIR": tmp, "XDG_CACHE_HOME": tmp}
            for h in SILENT_RUN:
                r = subprocess.run([sys.executable, os.path.join(SCRIPTS, h)], cwd=tmp, env=env, input=payload,
                                   capture_output=True, text=True, timeout=30)
                self.assertEqual((r.returncode, r.stdout.strip()), (0, ""), f"{h} injects text in a clean session")
            r = subprocess.run([sys.executable, os.path.join(SCRIPTS, PROMPT_LINE)], cwd=tmp, env=env, capture_output=True,
                               text=True, timeout=30, input=json.dumps({"hook_event_name": "UserPromptSubmit"}))
            self.assertEqual((r.returncode, r.stdout.count("\n")), (0, 1))  # one line ...
            self.assertLess(len(r.stdout.encode()), 250)  # ... of at most 250 bytes (about 60 tokens) per prompt


if __name__ == "__main__":
    unittest.main()
