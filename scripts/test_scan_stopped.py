#!/usr/bin/env python3
"""review_checks.sh stops loudly: a run that ends early without a signal prints the finished rows, says SCAN STOPPED and exits non-zero; signals and intended exits are unchanged.

Runs /bin/bash (3.2 on macOS, where a set -u abort would otherwise exit 0) against made-up projects. Needs git and python3; installs and fetches nothing.
"""
import json
import shutil
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
LAST = 'echo "review_checks: NOT RUN: ${nr:-none}" >&2\n'


class Base(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)
        for name in ("bin", "out", "app", "empty"):
            (self.tmp / name).mkdir()
        for repo in ("app", "empty"):
            self.git(repo, "init", "-q")
        (self.tmp / "app/run.py").write_text("a = 1\n")
        (self.tmp / "app/bad.sh").write_text("if then\n")  # a row of the first scanner
        self.git("app", "add", "-A")
        self.git("app", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "commit", "-qm", "sample")
        self.script = SCRIPTS / "review_checks.sh"

    def git(self, repo, *args):
        subprocess.run(["git", "-C", str(self.tmp / repo), *args], check=True, capture_output=True)

    def shell(self, command):
        env = {"PATH": f"{self.tmp / 'bin'}:/usr/bin:/bin:/usr/sbin", "DCR_USER_BIN": "", "HOME": str(self.tmp), "TMPDIR": str(self.tmp / "out"),
               "REVIEW_OFFLINE": "1", "S": str(self.script), "P": str(self.tmp / "app"), "E": str(self.tmp / "empty")}
        proc = subprocess.run(["/bin/bash", "-c", command], cwd=self.tmp, env=env, capture_output=True, text=True, timeout=110,
                              preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))  # an ignored SIGINT cannot be trapped
        self.assertEqual(list((self.tmp / "out").glob("review.*")), [], "temp folder left behind")
        return proc


class Broken(Base):
    def breaking(self, line, before=LAST):
        """Point self.script at a copy of the skill scripts that runs `line` just before the line `before`."""
        shutil.copytree(SCRIPTS, self.tmp / "skill/scripts", ignore=shutil.ignore_patterns("__pycache__"))
        self.script = self.tmp / "skill/scripts/review_checks.sh"
        text = self.script.read_text()
        self.assertEqual(text.count("\n" + before), 1)
        self.script.write_text(text.replace("\n" + before, "\n" + line + "\n" + before))

    def stopped(self, command, stream):
        self.breaking(': "$never_set"')
        proc = self.shell(command)
        shown = getattr(proc, stream)
        self.assertNotEqual(proc.returncode, 0, shown[-2000:])
        self.assertIn("never_set: unbound variable", shown)
        self.assertIn("SCAN STOPPED before its end", shown)

    def test_on_the_screen(self):
        self.stopped('/bin/bash "$S" --full --repo "$P"', "stderr")

    def test_through_a_pipe(self):
        self.stopped('/bin/bash "$S" --full --repo "$P" 2>&1 | cat; exit ${PIPESTATUS[0]}', "stdout")

    def test_into_a_file(self):
        self.stopped('/bin/bash "$S" --full --repo "$P" >all 2>&1; r=$?; cat all; exit $r', "stdout")

    def test_the_finished_rows_are_printed(self):
        for line, code in ((': "$never_set"', 1), ("false", 1), ("(exit 7)", 7), ('broken() { : "$never_set"; }; { broken; } >/dev/null 2>&1', 1)):
            with self.subTest(line):
                shutil.rmtree(self.tmp / "skill", ignore_errors=True)
                self.script = SCRIPTS / "review_checks.sh"
                self.breaking(line, before="# report: ")
                proc = self.shell('/bin/bash "$S" --full --repo "$P"')
                self.assertEqual(proc.returncode, code, proc.stderr[-2000:])
                self.assertTrue(proc.stderr.endswith(f"SCAN STOPPED before its end (exit {code}): the result is incomplete\n"), proc.stderr[-2000:])
                rows = json.loads(proc.stdout)
                self.assertIn("bash-n", {r["tool"] for r in rows})
                self.assertTrue([r for r in rows if r["tool"] == "review_checks" and "cut short by an early exit" in r["message"]], rows)

    def test_a_reader_that_goes_away(self):
        proc = self.shell('/bin/bash "$S" --full --repo "$P" 2>&1 >rows | head -2 >/dev/null; r=${PIPESTATUS[0]}; cat rows; exit $r')  # shell() checks the temp folder
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")

    def test_a_signal_is_not_an_early_exit(self):
        self.breaking("kill -TERM $$", before="# report: ")
        proc = self.shell('/bin/bash "$S" --full --repo "$P"')
        self.assertEqual(proc.returncode, 143, proc.stderr[-2000:])
        self.assertIn("cut short by SIGTERM", proc.stderr)
        self.assertNotIn("SCAN STOPPED", proc.stderr)


class IntendedExits(Base):
    def ends(self, flags, code, repo='"$P"'):
        proc = self.shell(f'/bin/bash "$S" {flags} --repo {repo}')
        self.assertEqual(proc.returncode, code, f"{flags}: {proc.stderr[-2000:]}")
        self.assertNotIn("SCAN STOPPED", proc.stdout + proc.stderr, flags)
        return proc

    def test_refusals_and_listing(self):
        self.ends("--no-such-option", 2)
        self.ends("--base no-such-ref", 2)
        self.assertTrue(self.ends("--list-tools", 0).stdout.strip())

    def test_nothing_to_scan(self):
        self.ends("--base HEAD", 0)
        self.ends("--full", 0, '"$E"')

    def test_full_runs_without_and_with_findings(self):
        self.ends("--full", 0)
        stub = self.tmp / "bin/bandit"
        stub.write_text('#!/bin/sh\necho \'{"results": [{"filename": "run.py", "line_number": 1, "test_id": "B602"}]}\'\n')
        stub.chmod(0o755)
        self.assertIn("B602", self.ends("--full", 0).stdout)

    def test_extra_modes(self):
        for flags in ("--base HEAD --tests", "--base HEAD --fuzz", "--base HEAD --history"):
            with self.subTest(flags):
                self.ends(flags, 0)


if __name__ == "__main__":
    unittest.main()
