#!/usr/bin/env python3
"""Tests for train_yield.py and its landing_watchdog line: yield, re-rides, empty ledger, zero trains, the "at" and "start" stamps and sizes_since."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"))
import landing_watchdog as lw  # noqa: E402
import train_yield as ty  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(tempfile.mkdtemp(prefix="ty-"), "l.jsonl")

    def test_missing_and_empty_ledger_is_silent(self):
        self.assertEqual(ty.stats(self.p), (0, 0, {}))
        self.assertIsNone(ty.alarm(self.p))
        Path(self.p).write_text("")
        self.assertIsNone(ty.alarm(self.p))

    def test_low_yield_alarms_and_names_infra(self):
        for i in range(4):
            ty.record(self.p, f"t{i}", [10 + i, 20], [10 + i] if i == 0 else [])
        self.assertEqual(ty.stats(self.p)[:2], (4, 1))
        msg = ty.alarm(self.p)
        self.assertIn("1 of 4", msg)
        self.assertIn("infra", msg)

    def test_healthy_yield_is_silent(self):
        for i in range(4):
            ty.record(self.p, f"t{i}", [i, i + 100], [i])
        self.assertIsNone(ty.alarm(self.p))

    def test_reride_count_alarms_even_at_good_yield(self):
        for i in range(6):
            ty.record(self.p, f"t{i}", [7, 100 + i], [100 + i])
        self.assertEqual(ty.stats(self.p)[2], {"7": 5})
        self.assertIn("PR #7 re-rode 5 times", ty.alarm(self.p))

    def test_bad_lines_skipped(self):
        Path(self.p).write_text("not json\n{}\n")
        self.assertEqual(ty.stats(self.p)[:2], (0, 0))

    def test_yield_needs_four_trains(self):
        for i in range(3):
            ty.record(self.p, f"t{i}", [1, 2], [])
        self.assertIsNone(ty.alarm(self.p))

    def test_landed_pr_not_counted_as_reride_and_red_skipped(self):
        for i in range(6):
            ty.record(self.p, f"t{i}", [7, 100 + i], [100 + i])
        ty.record(self.p, "t9", [7], [7])
        self.assertEqual(ty.stats(self.p)[2], {})
        q = self.p + "2"
        for i in range(6):
            ty.record(q, f"r{i}", [1, 2], [], "red")
        self.assertEqual(ty.stats(q), (0, 0, {}))
        self.assertIsNone(ty.alarm(q))

    def test_cli_record_report_and_unwritable_ledger(self):
        sc = Path(ty.__file__)
        env = {**os.environ, "PERUN_TRAIN_LEDGER": self.p}
        r = subprocess.run([sys.executable, str(sc), "record", "t", "1 2", "1", "red"], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        r = subprocess.run([sys.executable, str(sc), "report"], env={**env, "PERUN_TRAIN_LEDGER": self.p}, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.splitlines()[0]), (0, "trains started=0"))
        bad = {**os.environ, "PERUN_TRAIN_LEDGER": "/nonexistent-dir/x.jsonl"}
        r = subprocess.run([sys.executable, str(sc), "record", "t", "1", ""], env=bad, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("train_yield:", r.stderr)

    def test_watchdog_line_and_fail_open(self):
        os.environ["PERUN_TRAIN_LEDGER"] = self.p
        self.addCleanup(os.environ.pop, "PERUN_TRAIN_LEDGER")
        self.assertIsNone(lw._train_yield("/nonexistent"))
        for i in range(4):
            ty.record(self.p, f"t{i}", [1, 2], [])
        self.assertIn("0 of 4", lw._train_yield("/nonexistent"))

    def test_record_stamps_at_from_the_function_and_the_cli(self):
        before = int(time.time())
        ty.record(self.p, "t1", [1, 2], [])
        r = subprocess.run([sys.executable, ty.__file__, "record", "t2", "3", ""], env={**os.environ, "PERUN_TRAIN_LEDGER": self.p}, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        after = int(time.time())
        recs = [json.loads(ln) for ln in Path(self.p).read_text().splitlines()]
        self.assertEqual([r["tag"] for r in recs], ["t1", "t2"])
        for r in recs:
            self.assertIsInstance(r["at"], int)
            self.assertTrue(before <= r["at"] <= after, (before, r["at"], after))

    def test_sizes_since_counts_the_trains_stamped_at_or_after_whatever_their_outcome(self):
        Path(self.p).write_text("\n".join([
            '{"prs": ["1", "2"], "at": 100}',
            '{"prs": ["3"], "outcome": "red", "at": 200}',
            '{"prs": ["1", "2", "3"]}',  # no "at": never after a decision
            "not json",
            '{"prs": ["4", "5", "6", "7"], "at": 300}',
            '{"prs": 5, "at": 400}',
            '{"at": 400}',
            '{"prs": ["1"], "at": "100"}',
        ]) + "\n")
        self.assertEqual(ty.sizes_since(self.p, 200), [1, 4])
        self.assertEqual(ty.sizes_since(self.p, 100), [2, 1, 4])
        self.assertEqual(ty.sizes_since(self.p, 301), [])

    def test_sizes_since_is_empty_for_a_missing_or_unreadable_ledger(self):
        self.assertEqual(ty.sizes_since(self.p, 0), [])
        self.assertEqual(ty.sizes_since(os.path.dirname(self.p), 0), [])

    def test_sizes_since_reads_only_the_window(self):
        for i in range(ty.WINDOW + 5):
            ty.record(self.p, f"t{i}", [1], [])
        self.assertEqual(ty.sizes_since(self.p, 0), [1] * ty.WINDOW)

    def test_record_stores_start_only_when_given(self):
        ty.record(self.p, "a", [1], [])
        ty.record(self.p, "b", [1], [], "", None, 1234)
        ty.record(self.p, "c", [1], [], "flaky", {1: "abc"}, "1235")
        a, b, c = [json.loads(ln) for ln in Path(self.p).read_text().splitlines()]
        self.assertNotIn("start", a)
        self.assertEqual((b["start"], c["start"], c["heads"]), (1234, 1235, {"1": "abc"}))

    def test_cli_record_takes_start_as_the_seventh_argument_and_ignores_a_bad_one(self):
        env = {**os.environ, "PERUN_TRAIN_LEDGER": self.p}

        def run(*a):
            r = subprocess.run([sys.executable, ty.__file__, "record", "t", "1 2", "", *a], env=env, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            return json.loads(Path(self.p).read_text().splitlines()[-1])

        self.assertEqual(run("", "1:abc", "1700000000")["start"], 1700000000)
        self.assertEqual(run("", "", "1700000001")["start"], 1700000001)  # empty HEADS still lets START through
        self.assertNotIn("heads", run("", "", "1700000001"))
        self.assertNotIn("start", run("", "1:abc"))  # the six-argument form is unchanged
        for bad in ("", "abc", "-5", "1.5", "\u0661\u0662\u0663", "9" * 11, "9" * 5000):
            self.assertNotIn("start", run("", "1:abc", bad), bad[:12])

    def test_sizes_since_counts_a_train_by_when_it_began_else_by_its_end_stamp(self):
        Path(self.p).write_text("\n".join([
            '{"prs": ["1", "2", "3"], "start": 100, "at": 500}',  # began before 200, ended after: not counted
            '{"prs": ["1", "2", "3", "4"], "start": 300, "at": 600}',
            '{"prs": ["5"], "at": 250}',  # recorded before "start" existed: its end stamp stands in
            '{"prs": ["6", "7"], "start": 400}',  # a start alone is enough
            '{"prs": ["8"], "start": "x", "at": 900}',  # an unusable start is skipped, not read as its end stamp
            '{"prs": ["9"]}',
        ]) + "\n")
        self.assertEqual(ty.sizes_since(self.p, 200), [4, 1, 2])
        self.assertEqual(ty.sizes_since(self.p, 301), [2])
        self.assertEqual(ty.sizes_since(self.p, 0), [3, 4, 1, 2])


class Measure(unittest.TestCase):
    """#1574 Measure items: wall-time p50, timeout share, lock waits. Every path is a temp path; no real ledger is read or written."""

    def setUp(self):
        d = tempfile.mkdtemp(prefix="ty-")
        self.p, self.w = os.path.join(d, "l.jsonl"), os.path.join(d, "w.jsonl")
        self.env = {**os.environ, "PERUN_TRAIN_LEDGER": self.p, "PERUN_WAIT_LEDGER": self.w}

    def report(self, env=None):
        r = subprocess.run([sys.executable, ty.__file__, "report"], env=env or self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout.splitlines()

    def test_report_prints_the_measures_after_the_existing_lines(self):
        Path(self.p).write_text("\n".join([
            '{"prs": ["1"], "landed": ["1"], "outcome": "", "start": 100, "at": 160}',
            '{"prs": ["2"], "landed": [], "outcome": "timeout", "start": 100, "at": 700}',
            '{"prs": ["3"], "landed": [], "outcome": "", "at": 800}',  # no start: not in the wall-time p50
            '{"prs": ["4"], "landed": [], "outcome": "red", "start": 1, "at": 9999}',  # red: left out of everything
        ]) + "\n")
        Path(self.w).write_text('{"lock": "a", "waited_s": 2, "outcome": "acquired", "at": 1}\nnot json\n'
                               '{"lock": "a", "waited_s": 10, "outcome": "deferred", "at": 2}\n')
        out = self.report()
        self.assertEqual(out[:3], ["trains started=3 landed=1 yield=0.33", "re-rides: none", "ok"])
        self.assertEqual(out[3:], ["train wall time p50=330s over 2 trains", "train timeouts=1 of 3 (33%)", "lock waits count=2 p50=6s max=10s"])

    def test_report_without_ledgers_prints_the_measures_without_error(self):
        self.assertEqual(self.report(), ["trains started=0", "re-rides: none", "ok", "train wall time p50=none over 0 trains",
                                        "train timeouts=0 of 0 (0%)", "lock waits count=0 p50=none max=0s"])
        Path(self.p).write_text("")
        Path(self.w).write_text("")
        self.assertEqual(self.report()[3:], ["train wall time p50=none over 0 trains", "train timeouts=0 of 0 (0%)", "lock waits count=0 p50=none max=0s"])

    def test_timeout_outcome_counts_as_a_ride_and_never_as_solo(self):
        for i in range(3):
            ty.record(self.p, f"t{i}", [7], [], "timeout", {7: "abc"})
        self.assertEqual(ty.stats(self.p), (3, 0, {"7": 2}))
        self.assertEqual(ty.solo(self.p, {"7": "abc"}, at=1), [])

    def test_record_wait_appends_only_waits_of_a_second_or_more(self):
        os.environ["PERUN_WAIT_LEDGER"] = self.w
        self.addCleanup(os.environ.pop, "PERUN_WAIT_LEDGER", None)
        ty.record_wait("long", 0.9, "acquired")
        self.assertFalse(os.path.exists(self.w))
        ty.record_wait("long", 1.0, "acquired")
        ty.record_wait("long", 7.9, "deferred")
        a, b = [json.loads(ln) for ln in Path(self.w).read_text().splitlines()]
        self.assertEqual((a["lock"], a["waited_s"], a["outcome"], b["waited_s"], b["outcome"]), ("long", 1, "acquired", 7, "deferred"))
        self.assertIsInstance(a["at"], int)

    def test_record_wait_survives_an_unwritable_path_and_no_repo(self):
        os.environ["PERUN_WAIT_LEDGER"] = os.path.join(self.w, "no", "such", "dir", "x.jsonl")
        self.addCleanup(os.environ.pop, "PERUN_WAIT_LEDGER", None)
        self.assertIsNone(ty.record_wait("long", 5, "acquired"))
        os.environ.pop("PERUN_WAIT_LEDGER")
        with tempfile.TemporaryDirectory() as nogit:  # outside a git repo with no env var: nothing recorded, no error
            r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {os.path.dirname(ty.__file__)!r}); import train_yield as t; t.record_wait('x', 5, 'acquired')"],
                               cwd=nogit, env={**self.env, "PERUN_WAIT_LEDGER": "", "GIT_CEILING_DIRECTORIES": nogit}, capture_output=True, text=True, timeout=60)
            self.assertEqual((r.returncode, r.stderr, os.listdir(nogit)), (0, "", []))


if __name__ == "__main__":
    unittest.main()
