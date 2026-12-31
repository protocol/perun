"""Tests for doctrine batch 5: scratch-repro chain from lane-preamble.md, and the widened `sk-` key rule in board_post.py.

The scratch test builds its own temp root with a throwaway git repo and never touches a real repo; it also checks
that the repo the test runs from has the same HEAD and index afterwards. Key-shaped fixtures are built at runtime."""
import hashlib
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-delivery/scripts"))
import board_post as bpost  # noqa: E402

GIT = ["git", "-c", "user.email=jane@example.com", "-c", "user.name=Jane Smith", "-c", "commit.gpgsign=false"]
COMMIT = shlex.join(GIT) + " commit -q --allow-empty -m x"


def snap(repo, env):
    """HEAD sha, branch tip sha and index digest of repo ('' for a missing piece)."""
    def git(*a):
        return subprocess.run(["git", "-C", str(repo), *a], env=env, capture_output=True, text=True).stdout.strip()
    idx = git("rev-parse", "--path-format=absolute", "--git-path", "index")
    digest = hashlib.sha256(Path(idx).read_bytes()).hexdigest() if idx and Path(idx).exists() else ""
    return git("rev-parse", "HEAD"), git("rev-parse", "refs/heads/main"), digest


class ScratchChain(unittest.TestCase):
    def test_failed_mktemp_stops_chain_but_not_semicolon_form(self):
        pre = (ROOT / ".claude/skills/agentic-delivery/templates/lane-preamble.md").read_text()
        m = re.search(r'`(d=\$\(mktemp -d "\$\{TMPDIR:-/tmp\}/lane\.XXXXXX"\) && cd "\$d" && …)`', pre)
        self.assertIsNotNone(m, "preamble lost its scratch-chain example")
        chained = m.group(1).replace("…", COMMIT)
        semi = chained.replace(" && ", "; ")
        outer = snap(ROOT, os.environ)
        with tempfile.TemporaryDirectory() as t:
            t = os.path.realpath(t)
            repo = os.path.join(t, "repo")
            os.mkdir(repo)
            # A shim forces the failure, so it does not depend on how the local mktemp treats a missing TMPDIR.
            os.mkdir(os.path.join(t, "bin"))
            shim = os.path.join(t, "bin", "mktemp")
            Path(shim).write_text("#!/bin/sh\necho 'mktemp: failed' >&2\nexit 1\n")
            os.chmod(shim, 0o755)
            env = {"PATH": os.path.join(t, "bin") + os.pathsep + os.environ["PATH"], "HOME": t, "GIT_CONFIG_GLOBAL": os.path.join(t, "gitconfig"),
                   "GIT_CEILING_DIRECTORIES": t, "TMPDIR": os.path.join(t, "no-such-dir")}
            subprocess.run(["git", "-C", repo, "init", "-q", "-b", "main"], env=env, check=True)
            subprocess.run([*GIT, "-C", repo, "commit", "-q", "--allow-empty", "-m", "base"], env=env, check=True)
            before = snap(repo, env)
            p = subprocess.run(["bash", "-c", chained], cwd=repo, env=env, capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0, "chain must fail when mktemp fails")
            self.assertEqual(snap(repo, env), before, "chain must not touch the repo")
            subprocess.run(["bash", "-c", semi], cwd=repo, env=env, capture_output=True, text=True)
            self.assertNotEqual(snap(repo, env), before, "the `;` form is the bug being guarded against")
        self.assertEqual(snap(ROOT, os.environ), outer, "test must not move the host repo")


class ApiKeyRule(unittest.TestCase):
    RULE = next(re.compile(rx) for name, rx in bpost.BUILTIN_RULES if name == "api key")

    def test_dash_and_underscore_bodies_match(self):
        body = "A1b2C3d4E5f6G7h8I9j0"
        for key in ("sk-" + body, "sk-" + "proj-" + body + "_xyz", "sk-" + "ant-" + "api03-" + body):
            self.assertTrue(self.RULE.search(f"key {key} end"), key)

    def test_words_ending_in_sk_do_not_match(self):
        for word in ("task-" + "a" * 30, "risk-" + "assessment-review-checklist-items", "sk-short"):
            self.assertIsNone(self.RULE.search(word), word)


if __name__ == "__main__":
    unittest.main()
