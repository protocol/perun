"""issue_gate.py records an issue as filed only when `gh issue create` printed one issue address on a host gh uses. Hermetic: stub gh
on PATH, temp dirs removed."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

GATE = pathlib.Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/issue_gate.py"
STUB = """#!/bin/sh
[ "$2" = list ] && { echo "[]"; exit 0; }
[ "$2" = create ] && printf %s "$STUB_OUT"
exit 0
"""
URL = "https://github.com/acme/widgets/issues/5"
TITLE = "Cache key ignores locale"


class T(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / "bin").mkdir()
        gh = self.d / "bin/gh"
        gh.write_text(STUB)
        gh.chmod(0o755)
        (self.d / "body.md").write_text("body")
        self.env = {**os.environ, "PATH": f"{self.d}/bin:{os.environ['PATH']}", "PERUN_DIR": str(self.d / "state")}
        for k in ("GH_REPO", "GH_HOST"):
            self.env.pop(k, None)

    def file(self, out, title=TITLE, **env):
        return subprocess.run([sys.executable, str(GATE), "file", "--title", title, "--body-file", "body.md", "--priority", "P2",
                               "--area", "ci"], capture_output=True, text=True, cwd=self.d, env={**self.env, "STUB_OUT": out, **env})

    def rows(self, name="issue-filed.jsonl"):
        p = self.d / "state" / name
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def assertConfirmed(self, out, **env):
        shutil.rmtree(self.d / "state", True)
        r = self.file(out + "\n", **env)
        self.assertEqual((r.returncode, r.stdout.strip(), self.rows()[-1].get("url")), (0, out, out), r.stderr)

    def assertUnconfirmed(self, out, **env):
        shutil.rmtree(self.d / "state", True)
        r = self.file(out, **env)
        self.assertEqual((r.returncode, r.stdout), (2, ""), out)
        self.assertIn("not confirmed", r.stderr)
        self.assertFalse(any("url" in x or x.get("failed") for x in self.rows()), self.rows())  # not filed, still counted

    def test_only_one_issue_address_is_recorded(self):
        self.assertConfirmed(URL)
        for out in ("", f"Warning: x\n{URL}\n", "Issue created, see the web page.\n", URL.replace("issues", "pull"),
                    URL.replace("github.com", "example.com")):
            self.assertUnconfirmed(out)

    def test_the_host_and_repository_gh_uses(self):
        company = URL.replace("github.com", "git.example.com")
        self.assertConfirmed(company, GH_HOST="git.example.com")
        self.assertConfirmed(company, GH_REPO="git.example.com/acme/widgets")
        self.assertConfirmed(URL, GH_REPO="Acme/Widgets")
        self.assertUnconfirmed(URL, GH_REPO="acme/other")
        subprocess.run(["git", "init", "-q", str(self.d)], check=True)
        subprocess.run(["git", "-C", str(self.d), "remote", "add", "origin", "git@git.example.com:someone/widgets.git"], check=True)
        self.assertConfirmed(company)  # the host comes from the remote; a fork may file in the upstream repository
        self.assertConfirmed(URL)

    def test_an_address_on_another_host_is_shown_with_the_way_out(self):
        subprocess.run(["git", "init", "-q", str(self.d)], check=True)
        subprocess.run(["git", "-C", str(self.d), "remote", "add", "origin", "git@work:acme/widgets.git"], check=True)  # an ssh alias
        r = self.file(URL.replace("github.com", "git.example.com") + "\n")
        self.assertEqual(r.returncode, 2)
        self.assertIn("https://git.example.com/acme/widgets/issues/5", r.stderr)
        self.assertIn("GH_HOST", r.stderr)
        self.assertNotIn("gh answered", self.file("", title="Parser drops quoted fields").stderr)

    def test_a_repeat_is_still_held_when_gh_said_something(self):
        self.file("Issue created.\n")
        r = self.file(URL)
        self.assertEqual(r.returncode, 1)
        self.assertIn("address not confirmed", r.stderr)

    def test_an_unconfirmed_queued_entry_is_set_aside_not_sent_again(self):
        row = {"title": TITLE, "body": "body", "priority": "P2", "area": "ci", "severity": "medium", "repo": ""}
        (self.d / "state").mkdir()
        (self.d / "state/issue-queue.jsonl").write_text(json.dumps(row) + "\n")
        r = self.file(URL, title="Parser drops quoted fields", STUB_OUT="")
        self.assertIn("queue: not confirmed", r.stderr)
        self.assertNotIn("queue: filed", r.stderr)
        self.assertEqual((self.rows("issue-queue.jsonl"), self.rows("issue-dropped.jsonl")), ([], [row]))


if __name__ == "__main__":
    unittest.main()
