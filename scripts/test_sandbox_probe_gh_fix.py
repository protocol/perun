"""#2530: sandbox_probe must not tell the reader to add a gh exclusion that the readable settings already list."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-delivery/scripts"))
import sandbox_probe  # noqa: E402

ADD = 'add "gh *" to sandbox.excludedCommands'
LISTED = "gh is listed in excludedCommands, but a script cannot use that exclusion; run `gh api rate_limit` as its own command."


def boom():
    raise OSError("x509: certificate signed by unknown authority")


class GhFixTests(unittest.TestCase):
    def gh_line(self, settings):
        with tempfile.TemporaryDirectory() as t:
            home, repo = Path(t) / "home", Path(t) / "repo"
            (home / ".claude").mkdir(parents=True)
            (repo / ".claude").mkdir(parents=True)
            if settings is not None:
                (repo / ".claude/settings.local.json").write_text(settings if isinstance(settings, str) else json.dumps(settings))
            old = os.environ.get("HOME")
            os.environ["HOME"] = str(home)
            try:
                items = [(n, boom if n == "gh" else (lambda: None), c, f) for n, _, c, f in sandbox_probe.checks(str(repo))]
                lines, bad = sandbox_probe.probe(items)
            finally:
                os.environ["HOME"] = old if old is not None else ""
        self.assertEqual(bad, 1)
        return next(x for x in lines if x.startswith("FAIL  gh"))

    def test_listed_gh_gets_alternate_text_still_fails(self):
        line = self.gh_line({"sandbox": {"excludedCommands": ["gh *"]}})
        self.assertIn(LISTED, line)
        self.assertNotIn(ADD, line)

    def test_unlisted_gh_keeps_default_text(self):
        self.assertIn(ADD, self.gh_line({"sandbox": {"excludedCommands": ["psql *"]}}))

    def test_unreadable_settings_keep_default_text(self):
        self.assertIn(ADD, self.gh_line("{not json"))


if __name__ == "__main__":
    unittest.main()
