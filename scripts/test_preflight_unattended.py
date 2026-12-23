#!/usr/bin/env python3
"""Tests for `preflight.py --unattended`: one test per check, each red on a seeded unsafe copy of a fictional repo and green on the fixed one."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

PF = pathlib.Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/preflight.py"
SETTINGS = {"sandbox": {"enabled": True, "allowUnsandboxedCommands": False},
            "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 .claude/skills/agentic-delivery/scripts/destructive_guard.py"}]}]},
            "permissions": {"ask": ["Bash(git push *)", "Bash(gh pr merge *)", "Bash(gh release create *)"]}}
POLICY = {"paid_api_calls": 5, "kill_switch": ".stop-run", "rollback_command": "git revert --no-edit HEAD", "credential_scope": "read-only"}
CHECKS = ["sandbox", "secrets", "credentials", "spend-cap", "kill-switch", "rollback", "human-gate"]


SEED = "AKIA" + "QXZPLMN5HHVFPZA2"  # built at runtime: never a literal secret in this file
STUB = """#!%s
import json, os, sys
a = sys.argv[1:]
rep = a[a.index("-r") + 1]
rec = {"argv": a, "cwd": os.getcwd(), "env": [k for k in os.environ if k.startswith("GITLEAKS_")],
       "cfg": open(a[a.index("-c") + 1]).read(), "ignore": open(a[a.index("-i") + 1]).read()}
cfg = rec["cfg"]
rec["base"] = open(cfg.split('"')[1]).read() if '"' in cfg else ""
open(os.environ["STUB_LOG"], "a").write(json.dumps(rec) + "\\n")
m = os.environ.get("STUB_MODE", "ok")
if m == "rc1":
    sys.exit(1)
json.dump({"nonlist": {"x": 1}, "hit": [{"RuleID": "stub-rule", "Commit": "", "File": "env.txt", "StartLine": 3, "Secret": os.environ["STUB_SEED"], "Match": os.environ["STUB_SEED"]}]}.get(m, []), open(rep, "w"))
""" % sys.executable


def git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "-c", "commit.gpgsign=false", *a],
                   check=True, capture_output=True)


def make(root, settings=SETTINGS, policy=POLICY):
    """A fictional safe repo under `root`; a settings/policy of None leaves that file out."""
    repo = pathlib.Path(tempfile.mkdtemp(dir=root))
    git(repo, "init", "-q")
    (repo / "app.txt").write_text("hello\n")
    for rel, data in ((".claude/settings.json", settings), (".perun/policy.json", policy)):
        if data is not None:
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(json.dumps(data))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    return repo


class Base(unittest.TestCase):
    stub = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.home = tempfile.mkdtemp(dir=self.root)  # empty HOME: only the repo's own settings apply
        self.bin = pathlib.Path(tempfile.mkdtemp(dir=self.root))
        self.log = pathlib.Path(self.root, "stub.log")
        if self.stub:
            (self.bin / "gitleaks").write_text(STUB)
            (self.bin / "gitleaks").chmod(0o755)

    def run_pf(self, repo, mode="ok", path=None):
        env = {**os.environ, "STUB_LOG": str(self.log), "STUB_MODE": mode, "STUB_SEED": SEED,
               "PATH": path if path is not None else (str(self.bin) + os.pathsep + os.environ["PATH"] if self.stub else os.environ["PATH"])}
        p = subprocess.run([sys.executable, str(PF), "--unattended", "--repo", str(repo), "--home", self.home], capture_output=True, text=True, env=env)
        lines = p.stdout.splitlines()
        self.assertEqual([l.split()[1].rstrip(":") for l in lines], CHECKS, p)  # one line per check, in order
        self.assertNotIn(SEED, p.stdout + p.stderr)  # a secret value is never printed
        return p.returncode, {l.split()[1].rstrip(":"): l for l in lines}

    def only_fails(self, repo, name, **kw):
        rc, lines = self.run_pf(repo, **kw)
        self.assertEqual(rc, 1)
        self.assertEqual([n for n, l in lines.items() if l.startswith("FAIL")], [name], lines)
        self.assertIn("FAIL " + name + ": ", lines[name])  # carries a fix
        return lines[name]


class Unattended(Base):
    def test_green_on_fixed_repo(self):
        rc, lines = self.run_pf(make(self.root))
        self.assertEqual(rc, 0, lines)
        self.assertTrue(all(l.startswith("PASS") for l in lines.values()))
        self.assertIn("pinned to HEAD", lines["secrets"])

    def test_sandbox(self):
        self.only_fails(make(self.root, {**SETTINGS, "sandbox": {"enabled": True}}), "sandbox")  # unsandboxed retry left open
        self.only_fails(make(self.root, {**SETTINGS, "sandbox": {"enabled": False, "allowUnsandboxedCommands": False}}), "sandbox")

    def test_secrets_cannot_evaluate(self):
        for mode in ("rc1", "nonlist"):
            self.assertIn("cannot evaluate", self.only_fails(make(self.root), "secrets", mode=mode))

    def test_secrets_hit_names_path_not_value(self):
        line = self.only_fails(make(self.root), "secrets", mode="hit")
        self.assertIn("stub-rule", line)
        self.assertIn("env.txt:3", line)
        self.assertIn("more)", line)  # one hit per scan

    def test_secrets_gitleaks_missing(self):
        git_dir = os.path.dirname(shutil.which("git"))
        self.assertIn("gitleaks missing", self.only_fails(make(self.root), "secrets", path=git_dir))

    def test_secrets_config_pinned_to_ref(self):
        repo = make(self.root)
        (repo / ".gitleaks.toml").write_text("# committed\n")
        (repo / ".gitleaksignore").write_text("committed-fingerprint\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "cfg")
        (repo / ".gitleaks.toml").write_text("# working tree edit\n")  # a change must not approve itself
        (repo / "new.txt").write_text("untracked\n")
        self.run_pf(repo)
        recs = [json.loads(l) for l in self.log.read_text().splitlines()]
        self.assertEqual(len(recs), 4)  # history, worktree, staged, untracked
        for r in recs:
            self.assertEqual(r["base"], "# committed\n")
            self.assertEqual(r["ignore"], "committed-fingerprint\n")
            self.assertEqual(r["env"], [])
            self.assertIn("--ignore-gitleaks-allow", r["argv"])

    def test_secrets_ignores_ambient_gitleaks_env(self):
        os.environ["GITLEAKS_CONFIG"] = "/nonexistent"
        self.addCleanup(os.environ.pop, "GITLEAKS_CONFIG", None)
        self.run_pf(make(self.root))
        self.assertEqual(json.loads(self.log.read_text().splitlines()[0])["env"], [])

    def test_secrets_working_tree_gitleaksignore_refused(self):
        for setup in (lambda r: (r / ".gitleaksignore").write_text("x\n"), lambda r: (r / ".gitleaksignore").symlink_to("app.txt"),
                      lambda r: (r / ".gitleaksignore").mkdir()):
            repo = make(self.root)
            setup(repo)
            self.assertIn("gitleaksignore differs", self.only_fails(repo, "secrets"))
        self.assertFalse(self.log.exists())  # gitleaks never ran

    def test_secrets_untracked_scan_is_relative(self):
        repo = make(self.root)
        (repo / "new.txt").write_text("untracked\n")
        self.run_pf(repo)
        r = [json.loads(l) for l in self.log.read_text().splitlines()][-1]
        self.assertEqual((r["argv"][0], r["argv"][-1], os.path.basename(r["cwd"])), ("dir", ".", "untracked"))  # relative paths: a path rule never sees the temp dir

    def test_credentials(self):
        self.only_fails(make(self.root, policy={**POLICY, "credential_scope": ""}), "credentials")

    def test_spend_cap(self):
        self.only_fails(make(self.root, policy={k: v for k, v in POLICY.items() if k != "paid_api_calls"}), "spend-cap")

    def test_kill_switch(self):
        self.only_fails(make(self.root, policy={**POLICY, "kill_switch": ""}), "kill-switch")

    def test_rollback(self):
        self.only_fails(make(self.root, policy={**POLICY, "rollback_command": " "}), "rollback")

    def test_human_gate_ask_rules(self):
        ask = ["Bash(git push *)", "Bash(gh release create *)"]  # merge is left unasked
        self.only_fails(make(self.root, {**SETTINGS, "permissions": {"ask": ask, "allow": ["Bash(gh pr merge *)"]}}), "human-gate")

    def test_human_gate_hook_not_wired(self):
        self.assertIn("destructive_guard.py", self.only_fails(make(self.root, {k: v for k, v in SETTINGS.items() if k != "hooks"}), "human-gate"))

    def test_human_gate_hooks_disabled(self):
        self.only_fails(make(self.root, {**SETTINGS, "disableAllHooks": True}), "human-gate")

    def test_human_gate_matcher_must_fire_on_bash(self):
        h = SETTINGS["hooks"]["PreToolUse"][0]
        self.only_fails(make(self.root, {**SETTINGS, "hooks": {"PreToolUse": [{**h, "matcher": "Edit"}]}}), "human-gate")
        self.only_fails(make(self.root, {**SETTINGS, "hooks": {"PreToolUse": [{**h, "matcher": "("}]}}), "human-gate")  # bad regex
        for m in ("", "*", "Edit|Bash"):
            rc, lines = self.run_pf(make(self.root, {**SETTINGS, "hooks": {"PreToolUse": [{**h, "matcher": m}]}}))
            self.assertTrue(lines["human-gate"].startswith("PASS"), (m, lines))

    def test_unevaluable_fails_closed(self):
        repo = make(self.root)
        (repo / ".perun/policy.json").write_text("{")  # unreadable policy: the four policy checks cannot be evaluated
        rc, lines = self.run_pf(repo)
        self.assertEqual(rc, 1)
        self.assertEqual([n for n, l in lines.items() if "cannot evaluate" in l], ["credentials", "spend-cap", "kill-switch", "rollback"])


GL = shutil.which("gitleaks")


@unittest.skipUnless(GL or os.environ.get("REQUIRE_GITLEAKS") == "1", "gitleaks not installed")
class RealGitleaks(Base):
    """The real scanner, run by ci.yml's gitleaks job with REQUIRE_GITLEAKS=1 (absence is then a failure, not a skip)."""
    stub = False
    ALLOW = "[extend]\nuseDefault = true\n[[allowlists]]\npaths = [\'\'\'env\\.txt\'\'\']\n"

    def seeded(self, on_side_branch=True):
        repo = make(self.root)
        if on_side_branch:
            git(repo, "checkout", "-q", "-b", "side")
        (repo / "env.txt").write_text("key=" + SEED + "\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "seed")
        if on_side_branch:
            git(repo, "checkout", "-q", "-")
        return repo

    def test_required_present(self):
        self.assertTrue(GL, "REQUIRE_GITLEAKS=1 but gitleaks is not on PATH")

    def test_seed_on_side_branch_fails(self):
        self.assertIn("aws", self.only_fails(self.seeded(), "secrets"))

    def test_working_tree_allowlist_does_not_clear_it(self):
        repo = self.seeded()
        (repo / ".gitleaks.toml").write_text(self.ALLOW)  # uncommitted: not R's config
        self.only_fails(repo, "secrets")

    def test_untracked_gitleaksignore_does_not_clear_it(self):
        repo = self.seeded()  # gitleaks also loads <source>/.gitleaksignore: it must not clear a committed seed
        rep = os.path.join(self.root, "rep.json")
        subprocess.run([GL, "git", "--log-opts=--all", "--no-banner", "--exit-code", "0", "-f", "json", "-r", rep, str(repo)], capture_output=True)
        (repo / ".gitleaksignore").write_text("".join(r["Fingerprint"] + "\n" for r in json.load(open(rep))))
        self.assertIn("gitleaksignore differs", self.only_fails(repo, "secrets"))

    def test_committed_path_allowlist_passes(self):
        repo = make(self.root)
        (repo / ".gitleaks.toml").write_text(self.ALLOW)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "allow")
        (repo / "env.txt").write_text("key=" + SEED + "\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "seed")
        self.assertTrue(self.run_pf(repo)[1]["secrets"].startswith("PASS secrets"))


if __name__ == "__main__":
    unittest.main()
