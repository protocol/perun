"""#2530: sandbox_probe must not tell the reader to add a gh exclusion that the readable settings already list. And its NOTE lines."""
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


class NoteTests(unittest.TestCase):
    def test_a_broken_form_is_a_note_and_no_failure(self):
        lines, bad = sandbox_probe.probe([("git", lambda: None, "c", "f")], [("x", boom, "x breaks", "y"), ("z", lambda: None, "z breaks", "q")])
        self.assertEqual((bad, lines[1]), (0, "NOTE  x: x breaks. Use: y"))
        self.assertEqual(len(lines), 3)  # a form that works says nothing
        self.assertIn("1/1 checks passed, 1 notes", lines[-1])

    def test_a_missing_program_is_no_note(self):
        lines, _ = sandbox_probe.probe([], [("x", lambda: sandbox_probe._sh("no-such-program-here"), "c", "u")])
        self.assertEqual(len(lines), 1)

    @unittest.skipIf(os.geteuid() == 0, "root may write everywhere")
    def test_temp_folder_without_its_slash(self):
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t) / "closed" / "tmp"
            tmp.mkdir(parents=True)
            tmp.parent.chmod(0o500)  # only the temp folder itself may be written, as in the sandbox
            old = os.environ.get("TMPDIR")
            try:
                os.environ["TMPDIR"] = str(tmp)
                with self.assertRaises(OSError):
                    sandbox_probe._joined()
                os.environ["TMPDIR"] = f"{tmp}/"
                sandbox_probe._joined()
            finally:
                tmp.parent.chmod(0o700)
                os.environ.pop("TMPDIR") if old is None else os.environ.update(TMPDIR=old)
            self.assertEqual(list(tmp.iterdir()), [])

    def test_the_forms_it_recommends_work_in_this_shell(self):
        use = {n: u for n, _, _, u in sandbox_probe.notes()}
        pipe = use["diff-pipe"].split(" (a recent")[0]
        for line in (f'f=$({use["temp-default"]}) && [ -f "$f" ] && rm "$f"', "echo a " + use["stderr-path"],
                     "cd / && " + pipe.replace("...", "echo a") + " && ! " + pipe.replace("...", "echo a", 1).replace("...", "echo b") + " >/dev/null"):
            sandbox_probe._sh(line)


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
