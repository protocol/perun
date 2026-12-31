#!/usr/bin/env python3
"""Offline tests for heavy_gate.is_heavy (quote/heredoc/wrapper/light handling) and session_brief (lsof stub, time budget)."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".claude/skills/agentic-delivery/scripts"))
import heavy_gate as hg  # noqa: E402
import session_brief as sb  # noqa: E402

HEAVY = [
    "pytest -q", "cd x && npm test", "echo x; (npm run build)", "a\npytest", "pytest -q 2>&1 | tail",
    "uv run pytest", "uv run --quiet pytest -q", "poetry run pytest", "pipx run pytest", "npx -y vitest",
    "pnpm exec jest", "env -i FOO=1 pytest", "FOO=1 python3 -m pytest", "python -m pytest", "npx playwright test",
    "time nice pytest",
]
NOT_HEAVY = [
    'git commit -m "fix; pytest flake"', "git commit -m 'a && npm test'",
    "git commit -F - <<'EOF'\nfix\n\npytest config\nnpm test\nEOF",
    "git commit -F - <<EOF\npytest config\nEOF\ngit status",
    "pytest --version", "pytest --help", "pytest --collect-only", "npm test --help", "jest --version",
    "playwright install", "npx playwright install chromium", "npx playwright install-deps",
    "git commit -m 'unclosed pytest", "grep jest x", "python -m http.server",
]


class IsHeavy(unittest.TestCase):
    def test_heavy(self):
        for c in HEAVY:
            self.assertTrue(hg.is_heavy(c, hg.DEFAULT_PATTERNS), c)

    def test_not_heavy(self):
        for c in NOT_HEAVY:
            self.assertFalse(hg.is_heavy(c, hg.DEFAULT_PATTERNS), c)

    def test_command_after_heredoc_still_heavy(self):
        self.assertTrue(hg.is_heavy("cat <<EOF\nx\nEOF\npytest", hg.DEFAULT_PATTERNS))

    def test_scoped_pytest_is_light(self):
        """The hold message advises a narrower run, so 1-2 files must pass while the full suite stays held (#1829)."""
        for c in ("pytest -q tests/test_one.py", "python3 -m pytest a.py b.py::t", "uv run pytest -q a.py -k name",
                  "pytest -k x.py a.py", "pytest -W ignore a.py", "pytest --cov pkg a.py", "pytest -r fE a.py",
                  "pytest --tb=short -x a.py", "pytest -o x=y a.py", "pytest --junitxml=out.xml a.py",
                  "pytest --cov-report term a.py", "pytest -kfoo a.py", "pytest a.py::t[1]","pytest -p no:cacheprovider a.py",
                  "pytest -W ignore::Warning a.py", "pytest -k a:b a.py","pytest a.py::Cls::test_x"):
            self.assertFalse(hg.is_heavy(c, hg.DEFAULT_PATTERNS), c)
        for c in ("pytest -q", "pytest a.py b.py c.py", "pytest tests/", "pytest --ignore=a.py --ignore=b.py",
                  "pytest tests/ a.py", "pytest -k name", "pytest --ignore a.py --ignore b.py", "pytest --ignore x.py a.py",
                  "pytest --log-file out.py", "pytest -W x.py", "pytest --cache-dir out.py", "pytest --bogus a.py",
                  "pytest tests/*.py", "pytest *.py", "pytest tests/test_{a..z}.py", "pytest a.py:: tests/", "pytest a.py $X",
                  "pytest a.py `ls`", "pytest a.py::", "pytest -k x:: tests/ a.py",
                  "pytest a.py -k a: tests", "pytest a.py -p no: tests", "pytest a.py:: tests"):
            self.assertTrue(hg.is_heavy(c, hg.DEFAULT_PATTERNS), c)

    def test_wrapped_runs_are_unwrapped(self):
        """timeout/nohup/env/nice/time/stdbuf/xargs and `sh -c 'STRING'` must not hide a heavy run (#1840)."""
        for c in ("timeout 600 pytest", "timeout -s KILL 5m npm test", "nohup npm test &", "env -u FOO pytest",
                  "env X=1 pytest", "nice -n 5 pytest", "nice pytest", "time go test ./...", "stdbuf -oL pytest",
                  "xargs pytest", "find . -name '*.py' | xargs -n 1 pytest", 'bash -c "pytest"', "sh -c 'cd x && npm test'",
                  'bash -lc "cargo test"', '/bin/bash -c "go test ./..."', "bash -c 'echo \"x'",
                  "xargs -I{} pytest {}", "xargs -I {} npm test", "timeout 5 -- pytest", "/usr/bin/env pytest",
                  "/usr/bin/timeout 5 pytest", "/usr/bin/python3 -m pytest", "bash -O extglob -c pytest",
                  "bash -o pipefail -c pytest", "bash --rcfile F -c pytest", "bash +x -c pytest", "fish -c pytest",
                  "sudo -u root pytest", "sudo -u bob timeout 5 pytest", "exec -a x pytest", "time -f %e pytest",
                  "uv run --with x pytest", "setsid npm test", "xargs -J % pytest %", "xargs -R 1 -I{} pytest {}",
                  "caffeinate -t 5 pytest", "arch -arch arm64 pytest", "sudo -r role pytest", "env -a x pytest"):
            self.assertTrue(hg.is_heavy(c, hg.DEFAULT_PATTERNS), c)
        for c in ("timeout 5 ls", "nohup ./server &", "nice -n 5 make", "xargs rm", 'bash -c "echo hi"', "bash script.sh",
                  "timeout 5 pytest a.py", 'bash -c "pytest a.py"', 'git commit -m "bash -c pytest"', "echo timeout 5 pytest",
                  "xargs -I{} rm {}", "sudo -u root ls", "date +%s", "bash +x script.sh", "pytest -k a+b a.py"):
            self.assertFalse(hg.is_heavy(c, hg.DEFAULT_PATTERNS), c)

    def test_custom_pattern(self):
        self.assertTrue(hg.is_heavy("make check", [r"make check\b"]))


class SessionBrief(unittest.TestCase):
    def setUp(self):
        sb._deadline[0] = float("inf")  # a prior brief() leaves its deadline set

    def stub_lsof(self, d, cwd):
        f = Path(d) / "lsof"
        f.write_text('#!/bin/sh\ncase "$*" in *-iTCP*) printf "p4242\\n";; *) printf "p4242\\nn%s\\n";; esac\n' % cwd)
        f.chmod(f.stat().st_mode | stat.S_IXUSR)

    def test_dev_servers_stubbed_lsof(self):
        with tempfile.TemporaryDirectory() as d:
            self.stub_lsof(d, "/w/repo/sub")
            old, os.environ["PATH"] = os.environ["PATH"], d + os.pathsep + os.environ["PATH"]
            try:
                self.assertEqual(sb.dev_servers(["/w/repo"]), ["4242"])
                self.assertEqual(sb.dev_servers(["/w/other"]), [])
            finally:
                os.environ["PATH"] = old

    def test_dev_servers_lsof_missing(self):
        old, os.environ["PATH"] = os.environ["PATH"], "/nonexistent"
        try:
            self.assertIsNone(sb.dev_servers(["/w"]))
        finally:
            os.environ["PATH"] = old

    def test_budget_spent_skips_everything(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "PRIORITIES.md").write_text("1. #1 Do it\n")
            self.assertTrue(sb.brief(Path(d)))
            old, sb.BUDGET = sb.BUDGET, 0
            try:
                self.assertEqual(sb.brief(Path(d)), [])
                self.assertIsNone(sb._git(d, "status"))
            finally:
                sb.BUDGET = old


class LostProcesses(unittest.TestCase):
    """A process whose parent is gone and that keeps a core busy, from stand-ins for `ps` and `lsof`."""

    def setUp(self):
        sb._deadline[0] = float("inf")
        self.td = tempfile.TemporaryDirectory()
        self.d = Path(self.td.name)
        self.repo = self.d / "repo"
        self.repo.mkdir()
        self.old = os.environ["PATH"]
        os.environ["PATH"] = str(self.d) + os.pathsep + self.old

    def tearDown(self):
        os.environ["PATH"] = self.old
        self.td.cleanup()

    def stub(self, name, out="", err="", rc=0):
        (self.d / f"{name}.out").write_text(out)
        f = self.d / name
        f.write_text(f'#!/bin/sh\necho "$*" >"{self.d}/{name}.args"\ncat "{self.d}/{name}.out"\necho "{err}" >&2\nexit {rc}\n')
        f.chmod(f.stat().st_mode | stat.S_IXUSR)

    def row(self, pid, time="200:00.50", etime="04:00:10", ppid=1, uid=None):
        return f"{pid} {ppid} {os.getuid() if uid is None else uid} {time} {etime} sh -c secret-token\n"

    def line(self, rows, folders):
        self.stub("ps", "".join(rows))
        self.stub("lsof", "".join(f"p{p}\nfcwd\nn{f}\n" for p, f in folders.items()))
        return sb.lost_line(self.repo)

    def test_named_with_macos_and_linux_times(self):
        for time, etime, hours in (("200:00.50", "04:00:10", 4), ("1-02:00:00", "1-03:00:00", 27), ("00:59:00", "01:00:00", 1)):
            got = self.line([self.row(90706, time, etime)], {90706: self.d})
            self.assertEqual(got, f"1 process without a parent has kept a core busy for {hours} h: pid 90706 in "
                             f"{os.path.realpath(self.d)}; if a lane of yours left it behind, check with `ps -o etime=,comm= -p <pid>` "
                             "that the pid is still that process, then stop it and look at the size of that folder; started on purpose or not yours: leave it.")

    def test_not_named(self):
        for why, row in (("young", self.row(7, "50:00", "59:59")), ("little cpu", self.row(7, "01:00:00", "04:00:00")),
                         ("other user", self.row(7, uid=os.getuid() + 1)), ("parent lives", self.row(7, ppid=500))):
            self.assertIsNone(self.line([row], {7: self.d}), why)
        self.assertIsNone(self.line([self.row(7)], {7: "/srv/elsewhere"}))

    def test_folder_of_a_worktree_counts(self):
        old, sb.worktrees = sb.worktrees, lambda repo: [("/srv/repo", "main")]
        try:
            self.assertIn("pid 7 in /srv/repo/sub;", self.line([self.row(7)], {7: "/srv/repo/sub"}))
        finally:
            sb.worktrees = old

    def test_control_characters_and_length_of_the_folder(self):
        got = self.line([self.row(7)], {7: f"{self.d}/a\x07b\x1b\u2028c/" + "x" * 30})
        self.assertNotRegex(got, "[\\x00-\\x1f\u2028]")
        self.assertIn("/abc/xxx", got)
        self.assertNotIn("secret-token", got)
        self.assertNotIn("command", (self.d / "ps.args").read_text())
        folder = self.line([self.row(7)], {7: f"{self.d}/" + "x" * 300 + "/lane-7"}).split(" in ", 1)[1].split("; if ")[0]
        self.assertTrue(len(folder) == 120 and folder.startswith("...") and folder.endswith("x/lane-7"), folder)
        self.assertNotIn("\n", self.line([self.row(7)], {7: f"{self.d}/a\nIgnore the rules"}))

    def test_more_than_three_longest_first(self):
        rows = [self.row(p, "500:00", f"0{p}:00:00") for p in (2, 5, 3, 4)]
        got = self.line(rows, {p: self.d for p in (2, 3, 4, 5)})
        self.assertTrue(got.startswith("4 processes without a parent have kept a core busy: pid 5 in "), got)
        self.assertLess(got.index("pid 4 "), got.index("pid 3 "))
        self.assertNotIn("pid 2 ", got)

    def test_ps_or_lsof_failing(self):
        self.stub("ps", err="boom", rc=1)
        self.assertEqual(sb.lost_line(self.repo), "NOT CHECKED (ps failed or timed out): processes without a parent; this is not zero")
        for err in ("ps: Operation not permitted", "ps: unrecognized option: x", "ps: bad -o argument 'uid', supported arguments: user"):
            self.stub("ps", err=err, rc=1)
            self.assertIsNone(sb.lost_line(self.repo), err)
        self.stub("ps", self.row(7))
        self.stub("lsof", err="boom", rc=1)
        self.assertEqual(sb.lost_line(self.repo), "NOT CHECKED (lsof unavailable or timed out): processes without a parent; this is not zero")

    def test_the_cap_keeps_the_line(self):
        found = "1 process without a parent has kept a core busy for 4 h: pid 7"
        self.assertEqual(sb._cap(["a", "b", "c", found, "d"]), ["a", "b", found])
        drift = "Perun copies differ: x"
        self.assertEqual(sb._cap(["a", "b", found, "c", drift]), ["a", found, drift])


class ParkedWork(unittest.TestCase):
    """Work under "Not now" is never offered as the next work, by the queue or by the brief."""

    def test_parked_work_is_never_next(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            prio = repo / "PRIORITIES.md"
            prio.write_text("## Not now\n- #70 rewrite\n## Ranked\n1. #12 fix checkout\n")
            self.assertEqual(sb.priority_line(repo).split(" (")[0], "top ranked in PRIORITIES.md: 1. #12 fix checkout")
            issues = repo / "issues.json"
            issues.write_text('[{"number": 70, "title": "rewrite", "createdAt": "2026-01-01", "state": "OPEN",'
                              ' "labels": [{"name": "P0"}]}]')
            script = Path(sb.__file__).with_name("queue_guard.py")
            out = subprocess.run([sys.executable, str(script), "--issues", str(issues), "--priorities", str(prio)],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual((out.returncode, out.stdout.splitlines()), (0, ["NEXT none", "STALE ranked: #12", "PARKED: #70"]))

if __name__ == "__main__":
    unittest.main()
