#!/usr/bin/env python3
"""check_runner.py: off by default, only listed commands, a changed list, stale and foreign results."""
import contextlib, io, json, os, pty, pwd, select, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"
sys.path.insert(0, str(SCRIPTS))
import check_runner  # noqa: E402


class CheckRunner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.repo, self.conf, self.home = root / "repo", root / ".config", root
        (self.repo / ".perun").mkdir(parents=True)
        self.mark = root / "ran"
        env = mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(self.conf), "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})
        env.start()
        self.addCleanup(env.stop)
        self.account(root)
        self.git("init", "-q")
        self.listed({"ok": ["touch", str(self.mark)], "bad": ["false"]})

    def account(self, home):
        """The home folder the system names for this account, as check_runner asks for it."""
        who = mock.patch("pwd.getpwuid", return_value=mock.Mock(pw_dir=str(home)))
        who.start()
        self.addCleanup(who.stop)

    def git(self, *a):
        subprocess.run(["git", "-C", str(self.repo), *a], check=True, capture_output=True)

    def listed(self, checks):
        (self.repo / ".perun/checks.json").write_text(json.dumps(checks))
        self.git("add", "-A")
        self.git("commit", "-qm", "c", "--allow-empty")

    def call(self, *a, answer="yes", tty=True):
        out = io.StringIO()
        with mock.patch("sys.stdin.isatty", return_value=tty), mock.patch("builtins.input", return_value=answer), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_runner.main([*a, str(self.repo)])
        return code, out.getvalue()

    def terminal(self, answer, *a):
        """check_runner.py as a real process on a real terminal; answers its question. (exit code, output)."""
        try:
            pid, fd = pty.fork()
        except OSError as e:  # an agent sandbox refuses pseudo-terminals
            self.skipTest(f"no pseudo-terminal here: {e}")
        if not pid:
            stub = ("import pwd, runpy, sys, types; home, script = sys.argv[1:3]; pwd.getpwuid = lambda uid: types.SimpleNamespace(pw_dir=home); "
                    "sys.path.insert(0, script.rsplit('/', 1)[0]); sys.argv = [script, *sys.argv[3:]]; runpy.run_path(script, run_name='__main__')")
            os.execv(sys.executable, [sys.executable, "-I", "-c", stub, str(self.home), str(SCRIPTS / "check_runner.py"), *a, str(self.repo)])
        out, sent, end = b"", False, time.time() + 30
        try:
            while time.time() < end:
                if not select.select([fd], [], [], 1)[0]:
                    continue
                try:
                    got = os.read(fd, 4096)
                except OSError:  # Linux reports the closed terminal as an error, macOS as an empty read
                    got = b""
                if not got:
                    break
                out += got
                if not sent and b"Type yes:" in out:
                    os.write(fd, answer.encode() + b"\n")
                    sent = True
            else:
                os.kill(pid, signal.SIGKILL)
        finally:
            os.close(fd)
            status = os.waitpid(pid, 0)[1]
        return os.waitstatus_to_exitcode(status), out.decode(errors="replace")

    def test_repository_settings_start_nothing_before_yes(self):
        for name in "ab":
            (self.repo / name).write_text("x\n")
        self.listed({"ok": ["touch", str(self.mark)]})
        self.assertEqual(self.call("allow")[0], 0)
        started, hooks = self.repo.parent / "started", self.repo.parent / "hooks"
        trap = f"echo x >> '{started}'"
        hooks.mkdir()
        (hooks / "post-index-change").write_text(f"#!/bin/sh\n{trap}\n")
        (hooks / "post-index-change").chmod(0o755)
        for key, value in (("filter.x.clean", f"{trap}; cat"), ("filter.y.process", f"{trap}; false"),
                           ("core.fsmonitor", trap), ("core.hooksPath", str(hooks)), ("core.pager", trap),
                           ("pager.rev-parse", trap), ("pager.status", trap), ("diff.external", trap),
                           ("alias.rev-parse", f"!{trap}")):
            self.git("config", key, value)
        (self.repo / ".git/info").mkdir(exist_ok=True)
        (self.repo / ".git/info/attributes").write_text("a filter=x diff=x\nb filter=y\n")
        for name in "ab":
            os.utime(self.repo / name, (1, 1))
        code, out = self.terminal("no", "run", "ok")
        self.assertFalse(started.exists(), "a repository setting started a program before yes")
        self.assertEqual(code, 69, out)
        self.assertIn("not confirmed", out)
        self.assertFalse(self.mark.exists())

    def test_dirty_tree_is_refused_after_yes(self):
        self.assertEqual(self.call("allow")[0], 0)
        (self.repo / "new").write_text("x")
        code, out = self.terminal("yes", "run", "ok")
        self.assertEqual(code, 69, out)
        self.assertIn("Type yes:", out)
        self.assertIn("uncommitted", out)
        self.assertFalse(self.mark.exists())

    def test_off_by_default(self):
        code, out = self.call("run", "ok")
        self.assertEqual(code, 69)
        self.assertIn("off for this project", out)
        self.assertFalse(self.mark.exists())
        code, out = self.call("result", "ok", tty=False)
        self.assertEqual(code, 69)
        self.assertIn(" allow ", out)
        self.assertIn(" run ok ", out)

    def test_switching_on_and_running_need_the_person(self):
        self.assertEqual(self.call("allow", tty=False)[0], 69)
        self.assertEqual(self.call("allow", answer="y")[0], 69)
        self.assertEqual(self.call("run", "ok")[0], 69)  # still off
        self.assertEqual(self.call("allow")[0], 0)
        self.assertEqual(self.call("run", "ok", tty=False)[0], 69)
        self.assertEqual(self.call("run", "ok", answer="")[0], 69)
        self.assertFalse(self.mark.exists())

    def test_pass_fail_and_command_shown(self):
        self.call("allow")
        code, out = self.call("run", "ok")
        self.assertEqual(code, 0, out)
        self.assertIn(f"touch {self.mark}", out)
        self.assertTrue(self.mark.exists())
        self.assertEqual(self.call("result", "ok", tty=False)[0], 0)
        self.assertEqual(self.call("run", "bad")[0], 1)
        self.assertEqual(self.call("result", "bad", tty=False)[0], 1)
        self.assertEqual(self.call("off")[0], 0)
        self.assertEqual(self.call("result", "ok")[0], 69)

    def test_not_listed(self):
        self.call("allow")
        for verb in ("run", "result"):
            code, out = self.call(verb, "other")
            self.assertEqual(code, 69)
            self.assertIn("not listed", out)

    def test_changed_list(self):
        self.call("allow")
        self.call("run", "ok")
        self.mark.unlink()
        self.listed({"ok": ["touch", str(self.mark), "x"]})
        code, out = self.call("run", "ok")
        self.assertEqual(code, 69)
        self.assertIn("changed since it was allowed", out)
        self.assertFalse(self.mark.exists())
        self.assertEqual(self.call("result", "ok")[0], 69)

    def test_other_commit_dirty_tree_and_old_result(self):
        self.call("allow")
        self.call("run", "ok")
        (self.repo / "new").write_text("x")
        self.assertIn("changes the result does not cover", self.call("result", "ok")[1])
        self.assertIn("uncommitted", self.call("run", "ok")[1])
        self.git("add", "-A")
        self.git("commit", "-qm", "d")
        code, out = self.call("result", "ok")
        self.assertEqual(code, 69)
        self.assertIn("from commit", out)
        self.call("run", "ok")
        with mock.patch("time.time", return_value=time.time() + 25 * 3600):
            code, out = self.call("result", "ok")
        self.assertEqual(code, 69)
        self.assertIn("older than 24 hours", out)

    def test_no_verdict_replaces_an_older_pass(self):
        self.listed({"ok": ["sh", "-c", f"test ! -e {self.mark} || sleep 30"]})
        self.call("allow")
        self.assertEqual(self.call("run", "ok")[0], 0)
        self.mark.write_text("")
        self.assertEqual(self.call("run", "ok", "--timeout", "0.005")[0], 69)
        self.assertIn("no verdict", self.call("result", "ok")[1])

    def test_missing_program_and_dirtying_check(self):
        self.listed({"gone": ["./no-such-program"], "dirty": ["touch", "left-over"]})
        self.call("allow")
        self.assertEqual(self.call("run", "gone")[0], 69)
        self.assertIn("tree-changed", self.call("run", "dirty")[1])

    def test_hidden_text_and_settings_inside_project(self):
        self.listed({"ok": ["echo", "a\u001b[2Kb"]})
        self.assertEqual(self.call("allow")[0], 69)
        self.listed({"ok": ["true"]})
        self.account(self.repo)
        self.assertIn("inside the project", self.call("allow")[1])

    def test_home_and_xdg_variables_do_not_move_the_receipt(self):
        """A folder that an agent filled and named in the environment is never read."""
        self.call("allow")
        self.assertEqual(self.call("run", "ok")[0], 0)
        prepared = self.home  # holds .config/perun/... with an approval and a receipt that read as passed
        self.account(self.home / "account")
        with mock.patch.dict(os.environ, {"HOME": str(prepared), "XDG_CONFIG_HOME": str(prepared / ".config")}):
            code, out = self.call("result", "ok", tty=False)
        self.assertEqual(code, 69, out)
        self.assertNotIn("run by the person", out)

    def test_nothing_readable_is_69_not_failed(self):
        """Without git, or with a settings folder that cannot be read, nothing ran: 69 and one sentence, never 1."""
        self.call("allow")
        self.assertIn(f"receipts read from {self.conf}", self.call("result", "ok")[1])
        with mock.patch("subprocess.run", side_effect=FileNotFoundError(2, "No such file or directory", "git")):
            code, out = self.call("result", "ok")
        self.assertEqual((code, out.count("\n")), (69, 1), out)
        with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual(self.call("result", "ok")[0], 69)

    def test_without_the_pwd_module_is_69(self):
        """A Python without pwd (native Windows): one sentence and 69, never a traceback and 1."""
        code = "import runpy, sys; sys.modules['pwd'] = None; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
        r = subprocess.run([sys.executable, "-c", code, str(SCRIPTS / "check_runner.py"), "result", "ok", str(self.repo)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 69, r.stderr)

    def test_account_without_an_entry_is_69(self):
        with mock.patch("pwd.getpwuid", side_effect=KeyError("getpwuid(): uid not found")):
            self.assertEqual(self.call("result", "ok")[0], 69)

    def test_deeply_nested_list_is_69(self):
        (self.repo / ".perun/checks.json").write_text("[" * 100_000)
        self.assertEqual(self.call("result", "ok")[0], 69)

    def test_nothing_of_a_check_is_left_running(self):
        pid = self.mark.with_name("pid")
        self.listed({"bg": ["sh", "-c", f"sleep 30 & echo $! > {pid}"]})
        self.call("allow")
        self.assertEqual(self.call("run", "bg")[0], 0)
        for _ in range(50):
            try:
                os.kill(int(pid.read_text()), 0)
            except ProcessLookupError:
                return
            time.sleep(0.1)
        self.fail("the background process is still running")

    def test_receipt_for_another_list_does_not_count(self):
        self.call("allow")
        self.call("run", "ok")
        receipt = next(self.conf.rglob("ok.json"))
        receipt.write_text(json.dumps({**json.loads(receipt.read_text()), "list": "0" * 64}))
        code, out = self.call("result", "ok")
        self.assertEqual(code, 69, out)
        self.assertIn("another list", out)

    def test_probe_points_here_only_after_a_failure(self):
        import sandbox_probe
        for bad in (0, 1):
            out = io.StringIO()
            with mock.patch.object(sandbox_probe, "probe", return_value=(["a", "verdict"], bad)), \
                    contextlib.redirect_stdout(out):
                sandbox_probe.main([])
            self.assertEqual("check_runner.py" in out.getvalue(), bool(bad))
            self.assertTrue(out.getvalue().endswith("verdict\n"))


if __name__ == "__main__":
    unittest.main()
