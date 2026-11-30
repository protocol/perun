#!/usr/bin/env python3
"""#2234 --delegated rewrites PASS_TO_USER to REVISE; #2239 dissent and what_would_change_it use each seat's final-round text. Stubbed seats, no network."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

VECHE = Path(__file__).resolve().parent.parent / ".claude/skills/idea-critic/scripts/veche.py"
FAKE = '''import sys, json
cfg = json.load(open(sys.argv[1])); p = sys.stdin.read()
for lens, out in cfg.items():  # the critique prompt names no seat: a seat is the one whose own round-1 answer is absent from it
    if ("STAGE: CRITIQUE" in p and json.loads(out["r1"])["would_change_it"] not in p) or "LENS: " + lens + " " in p and "STAGE: CRITIQUE" not in p:
        print(out["crit" if "STAGE: CRITIQUE" in p else "r1"]); sys.exit()
'''
SCORES = {o: {"impact": 3} for o in ("do-nothing", "ship")}
SCORES["ship"]["impact"] = 5


def r1(verdict, would, scores=None):
    d = {"verdict": verdict, "claims": [], "would_change_it": would, "premortem": "p", "kill_criterion": "k", "leading_metric": "m"}
    return json.dumps(d if scores is None else {**d, "scores": scores})


def crit(verdict, would=None, attack=True):
    atk = [{"target": t, "text": "t", "evidence": "p.txt:1", "quote": "alpha"} for t in ("A", "B", "C")] if attack else []
    d = {"verdict": verdict, "attacks": atk, "ranking": []}
    return json.dumps({**d, "would_change_it": would} if would else d)


def run(cfg, *extra):
    d = Path(tempfile.mkdtemp())
    (d / "p.txt").write_text("alpha\n")
    (d / "fake.py").write_text(FAKE)
    (d / "cfg.json").write_text(json.dumps(cfg))
    r = subprocess.run([sys.executable, str(VECHE), "--cmd", f"{sys.executable} {d / 'fake.py'} {d / 'cfg.json'}", "--claim", "c",
                        "--steelman", "s", "--root", str(d), "--review-date", "2030-01-31", *extra], capture_output=True, text=True)
    return json.loads(r.stdout)


def seats(**kw):
    return {l: {"r1": a, "crit": b} for l, (a, b) in kw.items()}


class Delegated(unittest.TestCase):
    CFG = {l: {"r1": r1("PASS_TO_USER", "w", SCORES), "crit": "{}"} for l in ("skeptic", "better-way", "kill-criteria")}
    OPT = ("--option", "ship", "--criteria", "impact:1")

    def test_flag_rewrites_and_names_it_keeping_decision(self):
        base = run(self.CFG, *self.OPT)
        rec = run(self.CFG, *self.OPT, "--delegated")
        self.assertEqual((base["verdict"], base["decision"]), ("PASS_TO_USER", "ship"))
        self.assertEqual((rec["verdict"], rec["decision"]), ("REVISE", "ship"))
        self.assertIn("delegated: PASS_TO_USER becomes REVISE", rec["verdict_basis"])
        self.assertNotIn("delegated", base["verdict_basis"])

    def test_flag_leaves_other_verdicts_alone(self):
        cfg = {l: {"r1": r1("HOLD", "w"), "crit": "{}"} for l in self.CFG}
        rec = run(cfg, "--delegated")
        self.assertEqual(rec["verdict"], "HOLD")
        self.assertNotIn("delegated", rec["verdict_basis"])


class FinalRoundText(unittest.TestCase):
    def test_seat_that_moved_drops_its_old_condition_and_dissent(self):
        rec = run(seats(skeptic=(r1("PASS_TO_USER", "s-old"), "{}"), **{"better-way": (r1("PASS_TO_USER", "b-old"), "{}"),
                  "kill-criteria": (r1("REVISE", "k-old"), crit("PASS_TO_USER"))}))
        self.assertEqual(rec["verdict"], "PASS_TO_USER")
        self.assertEqual(rec["dissent"], [])
        self.assertEqual(rec["what_would_change_it"], ["round 1: s-old", "round 1: b-old"])

    def test_dissent_is_the_final_answer_of_a_seat_that_moved(self):
        rec = run(seats(skeptic=(r1("REVISE", "s-old"), "{}"), **{"better-way": (r1("REVISE", "b-old"), "{}"),
                  "kill-criteria": (r1("PASS_TO_USER", "k-old"), crit("HOLD", "k-final"))}))
        self.assertEqual(rec["verdict"], "REVISE")
        self.assertEqual(len(rec["dissent"]), 1)
        self.assertIn('"verdict": "HOLD"', rec["dissent"][0])
        self.assertNotIn("k-old", json.dumps(rec["dissent"]) + json.dumps(rec["what_would_change_it"]))
        self.assertIn("k-final", rec["what_would_change_it"])
        self.assertIn("round 1: s-old", rec["what_would_change_it"])

    def test_without_critique_text_is_unlabelled(self):
        rec = run({l: {"r1": r1("REVISE", "w"), "crit": "{}"} for l in ("skeptic", "better-way", "kill-criteria")})
        self.assertEqual(rec["what_would_change_it"], ["w", "w", "w"])


if __name__ == "__main__":
    unittest.main()
