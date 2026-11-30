#!/usr/bin/env python3
"""Veche batch (#2235 check_before_acting, #2237 pre-call cap estimate, #2238 retained-check calibration,
#2247 do-nothing synonyms, #2497 closer follow-ups). Stub commands, no model calls."""
import argparse, json, subprocess, sys, tempfile, unittest
from pathlib import Path

SK = Path(__file__).resolve().parent.parent / ".claude/skills/idea-critic/scripts"
sys.path.insert(0, str(SK))
import veche  # noqa: E402
import validate_verdict as vv  # noqa: E402

FAKE = '''import sys, json
p = sys.stdin.read()
if "STAGE: CRITIQUE" in p: print("{}")
elif "DECISION:" in p: print(json.dumps({"dissent": "twin says stop", "kill_criterion": "x by day 1"}))
else: print(sys.argv[1])
'''
BASE = {"verdict": "PASS_TO_USER", "claims": [], "would_change_it": "w", "kill_criterion": "x by day 1",
        "scores": {"go": {"impact": 5}, "do-nothing": {"impact": 1}}}


def run(seat, *extra, option="go", packet=None):
    d = Path(tempfile.mkdtemp())
    (d / "fake.py").write_text(FAKE)
    args = ["--cmd", f"{sys.executable} {d / 'fake.py'} '{json.dumps(seat)}'", "--claim", "c", "--steelman", "s", "--root", str(d),
            "--review-date", "2030-01-31", "--option", option, "--criteria", "impact:1", *extra]
    if packet:
        (d / "p.txt").write_text(packet)
        args += ["--packet", "p.txt"]
    r = subprocess.run([sys.executable, str(SK / "veche.py"), *args], capture_output=True, text=True)
    return json.loads(r.stdout), r, d


class Batch(unittest.TestCase):
    def test_2235_checkable_now_conditions_print_and_fill_the_field(self):
        rec, r, _ = run(dict(BASE, would_change_it="grep X finds Y", would_change_it_kind="checkable_now"), "--twin")
        self.assertEqual(rec["check_before_acting"], ["grep X finds Y"])
        self.assertIn("check before acting: grep X finds Y", r.stderr)
        self.assertIn("twin dissent: twin says stop", r.stderr)
        rec, r, _ = run(dict(BASE, would_change_it_kind="future"))
        self.assertEqual(rec["check_before_acting"], [])
        self.assertNotIn("check before acting", r.stderr)

    def test_2237_oversized_packet_costs_zero_calls_and_names_three_numbers(self):
        rec, r, _ = run(BASE, "--max-chars", "5000", packet="line\n" * 400)
        self.assertEqual((r.returncode, rec["verdict"], rec["cost"]["calls"]), (3, "COULD_NOT_DECIDE", 0))
        self.assertRegex(rec["reason"], r"packet is \d+ chars; the run is estimated at \d+ chars, over --max-chars 5000: rerun with --max-chars \d+")
        rec, r, _ = run(BASE, packet="line\n" * 400)
        self.assertEqual(r.returncode, 0)

    def test_2238_objection_a_retained_check_catches_is_a_note(self):
        covered = dict(BASE, verdict="REVISE", objection={"scenario": "scroll drops", "bad_outcome": "jump",
                                                         "existing_check": "on-screen position check", "why_it_misses": ""})
        rec, _, _ = run(covered)
        self.assertEqual(rec["verdict"], "PASS_TO_USER")
        self.assertIn("on-screen position check", rec["notes"][0])
        uncovered = dict(covered, objection=dict(covered["objection"], existing_check="none"))
        self.assertEqual(run(uncovered)[0]["verdict"], "REVISE")
        self.assertEqual(run(dict(covered, objection=dict(covered["objection"], why_it_misses="it reads a stale offset")))[0]["verdict"], "REVISE")
        self.assertIn("existing_check", veche.CONTRACT)

    def test_2247_do_nothing_synonym_option_is_refused(self):
        for syn in ("keep", "no-change", "status-quo"):
            rec, r, _ = run(BASE, option=syn)
            self.assertEqual((r.returncode, rec["verdict"]), (3, "COULD_NOT_DECIDE"), syn)
            self.assertIn("do-nothing", rec["reason"])

    def test_2497_reserved_option_names_and_malformed_go(self):
        for bad in ("flag", "go-if-x"):
            rec, r, _ = run(BASE, option=bad)
            self.assertEqual(r.returncode, 3, bad)
            self.assertIn("reserved", rec["reason"])
        d = Path(tempfile.mkdtemp())
        rec, _, d = run(BASE)
        f = d / "r.json"
        f.write_text(json.dumps(dict(rec, decision="go-if-x")))
        p = subprocess.run([sys.executable, str(SK / "validate_verdict.py"), "--file", str(f)], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)

    def test_2497_measurable_drops_labels_then_accepts_any_number_or_window(self):
        for bad in ("Phase 2 fails", "Phase 2 security review fails", "v2 rollout slips", "step 3 is late", "UNVERIFIED: 30 days", "#12 regresses"):
            self.assertFalse(vv.measurable([bad]), bad)
        for ok in ("10 incidents", "cost over $50", "30d", "48 hours", "fewer than 3 teams adopt", "3 customers complain", "x 1",
                   "checked daily", "reviewed yearly", "monthly drop", "by 2026-12-01", "phase 2 misses 5 users"):
            self.assertTrue(vv.measurable([ok]), ok)

    def test_2497_go_iffy_stays_a_legal_option(self):
        self.assertIsNone(vv.MALFORMED_GO.match("go-iffy"))
        self.assertTrue(vv.MALFORMED_GO.match("go-if_x"))
        self.assertNotIn("reserved", run(BASE, option="go-iffy")[0].get("reason", ""))

    def test_2238_no_existing_check_and_na_reason_follow_the_rules(self):
        ob = {"scenario": "s", "bad_outcome": "b", "existing_check": "no existing check", "why_it_misses": ""}
        self.assertEqual(run(dict(BASE, verdict="REVISE", objection=ob))[0]["verdict"], "REVISE")
        ob = dict(ob, existing_check="offset check", why_it_misses="n/a")
        self.assertEqual(run(dict(BASE, verdict="REVISE", objection=ob))[0]["verdict"], "PASS_TO_USER")
        self.assertEqual(run(dict(BASE, verdict="REVISE"))[0]["verdict"], "REVISE")

    def test_2247_synonyms_compare_lowercase_and_include_wait(self):
        for syn, msg in (("wait", "built-in do-nothing baseline"), ("Keep", "built-in do-nothing baseline"), ("FLAG", "reserved decision value")):
            rec, r, _ = run(BASE, option=syn)
            self.assertEqual(r.returncode, 3, syn)
            self.assertIn(msg, rec["reason"], syn)

    def test_2237_boundary_just_over_stops_just_under_runs(self):
        rec, _, _ = run(BASE, "--max-chars", "1", packet="x\n" * 50)
        est = int(__import__("re").search(r"estimated at (\d+)", rec["reason"]).group(1))
        self.assertGreaterEqual(int(__import__("re").search(r"rerun with --max-chars (\d+)", rec["reason"]).group(1)), est * 1.25)
        self.assertEqual(run(BASE, "--max-chars", str(est - 1), packet="x\n" * 50)[1].returncode, 3)
        self.assertEqual(run(BASE, "--max-chars", str(est), packet="x\n" * 50)[0]["cost"]["calls"] > 0, True)
        t, _, _ = run(BASE, "--twin", "--max-chars", "1", packet="x\n" * 50)
        self.assertGreater(int(__import__("re").search(r"estimated at (\d+)", t["reason"]).group(1)), est)

    def test_2497_run_tolerates_a_namespace_without_twin_cmd(self):
        ns = argparse.Namespace(root=".", lenses="skeptic,cto", chair=None, criteria=None, option=None, packet=None,
                                cmd=["x"], review_date="2030-01-31", review_days=30, claim="c", steelman="s", origin="agent-originated",
                                stakes=None, reversibility=None, dry_run=True, twin=False, seed=0, max_calls=9, max_chars=10**6,
                                max_seconds=60, timeout=5, delegated=False)
        self.assertEqual(veche.run(ns)["verdict"], "DRY_RUN")

    def test_2497_due_runs_alone_and_ignores_empty_outcomes_and_odd_dates(self):
        d = Path(tempfile.mkdtemp())
        for n, r in {"e": {"review_date": "2020-01-01", "outcome": ""}, "o": {"review_date": "2020-01-01", "outcome": {}},
                     "f": {"review_date": "2020-01-01", "outcome": False}, "c": {"review_date": "20200101"},
                     "k": {"review_date": "2020-01-01", "outcome": "done"}}.items():
            (d / f"{n}.json").write_text(json.dumps(r))
        got = {x["file"]: x for x in veche.due(str(d))}
        self.assertEqual(sorted(got), ["c.json", "e.json", "f.json", "o.json"])
        self.assertIn("error", got["c.json"])
        p = subprocess.run([sys.executable, str(SK / "veche.py"), "--due", str(d), "--claim", "c"], capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (2, ""))


if __name__ == "__main__":
    unittest.main()
