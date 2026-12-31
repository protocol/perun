#!/usr/bin/env python3
"""install.sh and the files a guard loads: a hook without one of them refuses every command or checks none. So an update that stops halfway
leaves the old skill whole, and --global-guards refuses a home folder in which any of them is missing. The copy that fails is a stand-in for a
full disk; every folder is a scratch folder."""
import re
import shutil
import subprocess
import unittest

from test_install_update_hygiene import ROOT, Release

SCRIPTS = ".claude/skills/agentic-delivery/scripts"
FULL_DISK = '#!/bin/sh\n[ "$1" = -R ] || exec /bin/cp "$@"\nmkdir -p "$3"; echo half > "$3/SKILL.md"; echo "cp: No space left on device" >&2; exit 1\n'


def loaded(names):
    """`names` and every script beside them that they load, by import or as a quoted file name."""
    todo, seen = list(names), set()
    while todo:
        n = todo.pop()
        f = ROOT / SCRIPTS / f"{n}.py"
        if n not in seen and f.is_file():
            seen.add(n)
            todo += [a or b for a, b in re.findall(r'^\s*(?:import|from) (\w+)|"(\w+)\.py"', f.read_text(), re.M)]
    return sorted(seen)


class Halfway(Release):
    def setUp(self):
        super().setUp()
        self.install()
        self.dest = self.repo / ".claude/skills/deep-code-review"

    def files(self):
        return {str(p.relative_to(self.dest)): p.read_bytes() for p in self.dest.rglob("*") if p.is_file()}

    def left(self):
        return sorted(p.name for p in (self.repo / ".claude").glob(".perun-new*"))

    def test_a_copy_that_fails_leaves_the_old_skill_whole(self):
        before = self.files()
        self.release(2)
        (self.tmp / "bin").mkdir()
        (self.tmp / "bin/cp").write_text(FULL_DISK)
        (self.tmp / "bin/cp").chmod(0o755)
        p = subprocess.run(["bash", str(self.src / "install.sh"), str(self.repo)], capture_output=True, text=True,
                           env={**self.env, "PATH": f"{self.tmp / 'bin'}:{self.env['PATH']}"})
        self.assertEqual((p.returncode, "No space left" in p.stderr), (1, True), p.stderr)
        self.assertEqual((self.files(), self.left()), (before, []))
        self.install()  # room again
        self.assertIn("body v2", (self.dest / "SKILL.md").read_text())
        self.assertEqual(self.backups(), [])

    def test_what_a_killed_run_left_is_cleared(self):
        want, mine = self.files(), self.tmp / "mine"
        half = self.repo / ".claude/.perun-new.1"
        (half / "scripts").mkdir(parents=True)
        (half / "scripts/half.py").write_text("half\n")
        mine.mkdir()
        (mine / "note.txt").write_text("keep\n")
        (self.repo / ".claude/.perun-new.2").symlink_to(mine)  # a link in its place is dropped, never followed
        self.install()
        self.assertEqual((self.files(), self.left(), (mine / "note.txt").read_text()), (want, [], "keep\n"))

    def test_a_variable_of_the_user_is_never_cleared(self):
        mine = self.tmp / "mine"
        mine.mkdir()
        (mine / "note.txt").write_text("keep\n")
        (self.skill / "SKILL.md").unlink()  # install.sh stops before its first copy
        p = subprocess.run(["bash", str(self.src / "install.sh"), str(self.repo)], capture_output=True, text=True, env={**self.env, "FRESH": str(mine)})
        self.assertEqual((p.returncode, (mine / "note.txt").read_text()), (1, "keep\n"), p.stderr)


@unittest.skipUnless(shutil.which("jq"), "install.sh --global-guards needs jq")
class GlobalGuards(Release):
    def test_every_file_that_the_guards_load_must_be_there(self):
        there = self.home / SCRIPTS
        shutil.copytree(ROOT / SCRIPTS, there, ignore=shutil.ignore_patterns("__pycache__"))
        env = {k: v for k, v in self.env.items() if k != "CLAUDE_CONFIG_DIR"}
        run = lambda: subprocess.run(["bash", str(ROOT / "install.sh"), "--global-guards"], capture_output=True, text=True, env=env)
        names = loaded(re.findall(r"(\w+)\.py", (ROOT / SCRIPTS / "../templates/global-guards.settings.json").read_text()))
        self.assertIn("shell_text", names)
        for n in names:
            (there / f"{n}.py").rename(self.tmp / "away.py")
            p = run()
            self.assertEqual((p.returncode, f"{n}.py there is missing" in p.stderr), (1, True), n)
            (self.tmp / "away.py").rename(there / f"{n}.py")
        self.assertEqual(run().returncode, 0)


if __name__ == "__main__":
    unittest.main()
