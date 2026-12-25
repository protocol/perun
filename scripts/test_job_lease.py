#!/usr/bin/env python3
"""Tests for the long-job lease (job_lease.py) and the queue lines waiters print (issue #1574).

Covers: the lease serializes two runs in one repo and fails closed on timeout; each run gets a unique PERUN_RUN_SUFFIX;
serial_gate, _lock.sh and train_land.sh waiters print "queued"/"waiting" lines at the PERUN_QUEUE_NOTE_SECS interval.
Everything lives in temp dirs; no signals, no process-table matching, no host-wide effects. Run: python3 scripts/test_job_lease.py
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SC = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"
os.environ["PERUN_WAIT_LEDGER"] = os.devnull  # no test (in-process or child) reaches a real wait ledger; the ledger tests point it at a temp file
ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "PYTHONDONTWRITEBYTECODE": "1"}
ENV.pop("PERUN_RUN_SUFFIX", None)


def lease(repo, *args, env=None, **kw):
    return subprocess.run([sys.executable, str(SC / "job_lease.py"), *args], cwd=repo, capture_output=True, text=True,
                          env={**ENV, **(env or {})}, **kw)


class JobLease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True, env=ENV)

    def test_suffix_unique_and_identifier_safe(self):
        a, b = (lease(self.repo, "suffix").stdout.strip() for _ in range(2))
        self.assertNotEqual(a, b)
        self.assertRegex(a, r"^[0-9]+_[0-9a-f]{6}$")

    def test_run_propagates_exit_code_and_exports_suffix(self):
        out = self.repo / "out"
        r = lease(self.repo, "run", "--", sys.executable, "-c",
                  f"import os,sys; open({str(out)!r},'w').write(os.environ['PERUN_RUN_SUFFIX']); sys.exit(7)")
        self.assertEqual(r.returncode, 7)
        self.assertRegex(out.read_text(), r"^[0-9]+_[0-9a-f]{6}$")

    def test_second_run_waits_prints_queue_line_and_never_runs_on_timeout(self):
        ready, release, ran = (self.repo / n for n in ("ready", "release", "ran"))
        hold = (f"import os,time; open({str(ready)!r},'w').close()\n"
                f"while not os.path.exists({str(release)!r}): time.sleep(0.05)")
        first = subprocess.Popen([sys.executable, str(SC / "job_lease.py"), "run", "--", sys.executable, "-c", hold],
                                 cwd=self.repo, env=ENV)
        try:
            for _ in range(200):
                if ready.exists():
                    break
                time.sleep(0.05)
            self.assertTrue(ready.exists(), "first run never took the lease")
            r = lease(self.repo, "run", "--timeout", "1", "--", sys.executable, "-c", f"open({str(ran)!r},'w')",
                      env={"PERUN_QUEUE_NOTE_SECS": "0.2"})
            self.assertEqual(r.returncode, 124)
            self.assertIn("queued", r.stderr)
            self.assertFalse(ran.exists(), "command ran without the lease")
            other = lease(self.repo, "run", "--name", "other", "--", sys.executable, "-c", "pass")
            self.assertEqual(other.returncode, 0, "a different lease name must not block")
        finally:
            release.touch()
            first.wait(timeout=30)
        self.assertEqual(first.returncode, 0)
        self.assertEqual(lease(self.repo, "run", "--", sys.executable, "-c", "pass").returncode, 0)

    def test_nested_run_of_the_same_name_is_reentrant(self):
        out = self.repo / "nested"
        js = str(SC / "job_lease.py")
        inner = (f"import subprocess,sys; sys.exit(subprocess.run([sys.executable,{js!r},'run','--timeout','1','--',"
                 f"sys.executable,'-c',\"open({str(out)!r},'w').write('ok')\"]).returncode)")
        r = lease(self.repo, "run", "--", sys.executable, "-c", inner)
        self.assertEqual((r.returncode, out.read_text() if out.exists() else None), (0, "ok"), r.stderr)

    def test_fails_closed_without_repo_command_or_safe_name(self):
        with tempfile.TemporaryDirectory() as nogit:
            r = lease(nogit, "run", "--", sys.executable, "-c", "print('ran')", env={"GIT_CEILING_DIRECTORIES": nogit})
            self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertEqual(lease(self.repo, "run").returncode, 2)
        self.assertEqual(lease(self.repo, "run", "--name", "../x", "--", "true").returncode, 2)


class WaitLedger(unittest.TestCase):
    """#1574 lock wait: a wait of >= 1 s that ends appends one line to PERUN_WAIT_LEDGER; a shorter one none; a bad path changes nothing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.led = self.d / "wait.jsonl"
        self.lock = self.d / "g.lock"
        self.ready, self.release = self.d / "ready", self.d / "release"
        hold = (f"import os,time; open({str(self.ready)!r},'w').close()\n"
                f"while not os.path.exists({str(self.release)!r}) and time.time() < {time.time() + 90}: time.sleep(0.05)")
        self.holder = subprocess.Popen([sys.executable, str(SC / "serial_gate.py"), "run", "--lock-dir", str(self.lock), "--", sys.executable, "-c", hold],
                                       env=ENV)
        self.addCleanup(self.holder.wait, 30)
        self.addCleanup(self.release.touch)
        for _ in range(200):
            if self.ready.exists():
                break
            time.sleep(0.05)
        self.assertTrue(self.ready.exists(), "holder never took the lock")

    def gate(self, timeout, led, *flags):
        """serial_gate.py run exactly as a caller starts it: python3 -I (no script dir on sys.path), a temp ledger."""
        # timeout=60 is a hang guard only, under the holder's 90 s: a gate that ignores --timeout runs into it
        r = subprocess.run([sys.executable, "-I", str(SC / "serial_gate.py"), "run", "--lock-dir", str(self.lock), "--timeout", str(timeout), *flags, "--",
                            sys.executable, "-c", f"open({str(self.d / 'ran')!r},'w')"],
                           capture_output=True, text=True, env={**ENV, "PERUN_WAIT_LEDGER": str(led)}, timeout=60)
        self.assertIsNone(self.holder.poll(), "the gate must give up by its own --timeout while the lock is still held")
        return r

    def test_i_mode_gate_still_blocks_and_records_a_deferred_wait(self):
        r = self.gate(1, self.led)
        self.assertEqual(r.returncode, 124, r.stderr)
        self.assertFalse((self.d / "ran").exists(), "the command ran without the lock")
        rec = [json.loads(ln) for ln in self.led.read_text().splitlines()]
        self.assertEqual([(x["lock"], x["outcome"]) for x in rec], [("g.lock", "deferred")])
        self.assertIn(rec[0]["waited_s"], range(1, 20))  # wide: on a busy computer the last look at the lock comes late
        self.assertIsInstance(rec[0]["at"], int)

    def test_slot_waiter_records_too(self):
        r = self.gate(1, self.led, "--slots", "1")
        self.assertEqual(r.returncode, 124, r.stderr)
        self.assertEqual(len(self.led.read_text().splitlines()), 1)

    def test_a_wait_under_a_second_appends_nothing(self):
        r = self.gate(0, self.led)  # 0: gives up at the first look, so no late wake-up can stretch the wait to a second
        self.assertEqual(r.returncode, 124, r.stderr)
        self.assertFalse(self.led.exists())

    def test_acquired_after_a_wait_appends_one_acquired_line(self):
        p = subprocess.Popen([sys.executable, "-I", str(SC / "serial_gate.py"), "run", "--lock-dir", str(self.lock), "--timeout", "10", "--", sys.executable, "-c", "pass"],
                             env={**ENV, "PERUN_WAIT_LEDGER": str(self.led), "PERUN_QUEUE_NOTE_SECS": "0.1"}, stderr=subprocess.PIPE, text=True)
        self.assertIn("queued", p.stderr.readline())  # the gate is really waiting: count from here, however late it started
        time.sleep(1.1)
        self.release.touch()
        p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0)
        rec = [json.loads(ln) for ln in self.led.read_text().splitlines()]
        self.assertEqual([(x["lock"], x["outcome"]) for x in rec], [("g.lock", "acquired")])
        self.assertGreaterEqual(rec[0]["waited_s"], 1)

    def test_an_unwritable_ledger_does_not_change_the_exit_code(self):
        r = self.gate(1, self.d / "no" / "such" / "dir" / "w.jsonl")
        self.assertEqual((r.returncode, (self.d / "ran").exists()), (124, False), r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_job_lease_waiter_records_the_lease_name(self):
        repo = self.d / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=ENV)
        done = self.d / "done"
        hold = (f"import os,time; open({str(self.d / 'r2')!r},'w').close()\n"  # holds until told, at most 60 s
                f"for _ in range(1200):\n if os.path.exists({str(done)!r}): break\n time.sleep(0.05)")
        first = subprocess.Popen([sys.executable, str(SC / "job_lease.py"), "run", "--name", "wl", "--", sys.executable, "-c", hold], cwd=repo, env=ENV)
        try:
            for _ in range(1200):
                if (self.d / "r2").exists():
                    break
                time.sleep(0.05)
            r = lease(repo, "run", "--name", "wl", "--timeout", "1", "--", "true", env={"PERUN_WAIT_LEDGER": str(self.led)})
        finally:
            done.touch()
            first.wait(timeout=60)
        self.assertEqual(r.returncode, 124, r.stderr)
        self.assertEqual([json.loads(ln)["lock"] for ln in self.led.read_text().splitlines()], ["wl"])


class QueueLines(unittest.TestCase):
    def test_lock_sh_waiter_repeats_its_line(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "l.lock"
            d.mkdir()
            (d / "pid").write_text(str(os.getpid()))  # a live holder: this test process
            (d / "ts").write_text(str(int(time.time())))
            r = subprocess.run(["bash", "-c", f'. "{SC}/_lock.sh"; lock_take "{d}" 3 30'], capture_output=True,
                               text=True, env={**ENV, "PERUN_QUEUE_NOTE_SECS": "1"})
            self.assertEqual(r.returncode, 1)
            self.assertGreaterEqual(len(re.findall(r"^waiting on lock", r.stderr, re.M)), 2, r.stderr)

    def test_train_land_lease_wait_prints_queue_line(self):
        for secs in ("1", "0", "0.2", "x"):  # a bad interval falls back to 120s and must not abort the wait
            with self.subTest(secs=secs):
                self._train_land(secs, expect_line=secs == "1")

    def test_lock_sh_survives_bad_interval(self):
        for secs in ("0", "0.2"):
            with tempfile.TemporaryDirectory() as t:
                d = Path(t) / "l.lock"
                d.mkdir()
                (d / "pid").write_text(str(os.getpid()))
                (d / "ts").write_text(str(int(time.time())))
                r = subprocess.run(["bash", "-c", f'. "{SC}/_lock.sh"; lock_take "{d}" 1 30'], capture_output=True,
                                   text=True, env={**ENV, "PERUN_QUEUE_NOTE_SECS": secs})
                self.assertEqual(r.returncode, 1, (secs, r.stderr))
                self.assertEqual(len(re.findall(r"^waiting on lock", r.stderr, re.M)), 1, (secs, r.stderr))

    def test_serial_gate_queue_note_gap_and_slot_holder(self):
        sys.path.insert(0, str(SC))
        import serial_gate as sg
        err = io.StringIO()
        real = sg.time.monotonic
        with contextlib.redirect_stderr(err):
            for now, want in ((118.7, 0), (118.8, 1)):  # 120s interval minus the 1.2s poll slack: gap stays <= 120
                sg.time.monotonic = lambda n=now: n
                try:
                    sg._queue_note("x", 0.0, 0.0)
                finally:
                    sg.time.monotonic = real
                self.assertEqual(err.getvalue().count("queued"), want, now)
        with tempfile.TemporaryDirectory() as t:
            fd = os.open(os.path.join(t, "lock"), os.O_RDWR | os.O_CREAT)
            os.write(fd, b'{"pid": 4242}')
            sg.fcntl.flock(fd, sg.fcntl.LOCK_EX)
            old, sg.QUEUE_NOTE_SECS = sg.QUEUE_NOTE_SECS, 0.2
            err = io.StringIO()
            try:
                with contextlib.redirect_stderr(err), self.assertRaises(sg.LockTimeout):
                    sg.acquire_slot(t, 1, 0.6)
            finally:
                sg.QUEUE_NOTE_SECS = old
                os.close(fd)
            self.assertIn('holder {"pid": 4242}', err.getvalue())

    def _train_land(self, secs, expect_line):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t) / "repo"
            repo.mkdir()
            git = ["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "user.email=t@example.com", "-c", "user.name=T"]
            subprocess.run(git + ["init", "-q"], cwd=repo, check=True, env=ENV)
            subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "base"], cwd=repo, check=True, env=ENV)
            hv = Path(t) / "hv"
            hv.mkdir()
            (hv / "heavy.exclusive").write_text(f"{os.getpid()} {int(time.time())}")  # a live holder
            r = subprocess.run(["bash", str(SC / "train_land.sh"), "tl", "1", "3"], cwd=repo, capture_output=True, text=True,
                               env={**ENV, "PERUN_HEAVY_DIR": str(hv / "heavy"), "LEASE_WAIT_SECS": "3", "VERIFY_CMD": "true", "UNION_DIRS": str(repo),
                                    "PERUN_QUEUE_NOTE_SECS": secs})
            self.assertEqual(r.returncode, 4, r.stderr)
            if expect_line:
                self.assertRegex(r.stderr, r"queued \d+s: another gate holds the exclusive heavy lease")
            self.assertNotRegex(r.stderr, r"syntax error|division by 0")


if __name__ == "__main__":
    unittest.main()
