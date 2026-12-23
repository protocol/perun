#!/usr/bin/env python3
"""#2629 self_scoring flag: a seat that says raises or holds turns REVISE into PASS_TO_USER and --delegated never rewrites it; neither changes nothing. Stubbed seats, no network."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

VECHE = Path(__file__).resolve().parent.parent / ".claude/skills/idea-critic/scripts/veche.py"
LENSES = ("skeptic", "better-way", "kill-criteria")
FAKE = '''import sys, json
cfg = json.load(open(sys.argv[1])); p = sys.stdin.read()
for lens, out in cfg.items():
    if "LENS: " + lens + " " in p and "STAGE: CRITIQUE" not in p:
        print(out); sys.exit()
'''


def seat(verdict, ss=None):
    d = {"verdict": verdict, "claims": [], "would_change_it": "w", "premortem": "p", "kill_criterion": "k", "leading_metric": "m"}
    return json.dumps({**d, "self_scoring": ss} if ss else d)


def run(votes, *extra, twin=None):
    d = Path(tempfile.mkdtemp())
    (d / "p.txt").write_text("alpha\n")
    (d / "fake.py").write_text(FAKE)
    (d / "cfg.json").write_text(json.dumps({**dict(zip(LENSES, votes)), **({"evil-twin": json.dumps({"dissent": "d", "self_scoring": twin})} if twin else {})}))
    r = subprocess.run([sys.executable, str(VECHE), "--cmd", f"{sys.executable} {d / 'fake.py'} {d / 'cfg.json'}", "--claim", "Raise the Acme rubric score",
                        "--steelman", "s", "--root", str(d), "--review-date", "2030-01-31", *extra, *(["--twin"] if twin else [])], capture_output=True, text=True)
    return json.loads(r.stdout)


class SelfScoring(unittest.TestCase):
    def test_raises_turns_revise_into_pass_to_user(self):
        rec = run([seat("REVISE", "raises"), seat("REVISE"), seat("REVISE")])
        self.assertEqual(rec["verdict"], "PASS_TO_USER")
        self.assertIn("self-scoring", rec["verdict_basis"])
        self.assertEqual(rec["self_scoring"], ["skeptic"])

    def test_delegated_keeps_pass_to_user(self):
        rec = run([seat("REVISE", "holds"), seat("REVISE"), seat("REVISE")], "--delegated")
        self.assertEqual(rec["verdict"], "PASS_TO_USER")
        self.assertNotIn("delegated: PASS_TO_USER becomes REVISE", rec["verdict_basis"])

    def test_delegated_keeps_flagged_pass_to_user_vote(self):
        rec = run([seat("PASS_TO_USER", "raises"), seat("PASS_TO_USER"), seat("PASS_TO_USER")], "--delegated")
        self.assertEqual(rec["verdict"], "PASS_TO_USER")

    def test_neither_is_unchanged(self):
        votes = [seat("REVISE", "neither"), seat("REVISE"), seat("REVISE")]
        self.assertEqual(run(votes)["verdict"], "REVISE")
        rec = run([seat("PASS_TO_USER", "neither")] * 3, "--delegated")
        self.assertEqual(rec["verdict"], "REVISE")
        self.assertNotIn("self_scoring", rec)

    def test_twin_raises_delegated_gives_pass_to_user(self):
        rec = run([seat("REVISE")] * 3, "--delegated", twin="raises")
        self.assertEqual(rec["verdict"], "PASS_TO_USER")
        self.assertIn("evil-twin", rec["self_scoring"])
        self.assertIn("evil-twin flagged raises", rec["verdict_basis"])

    def test_twin_neither_unchanged_and_junk_is_none(self):
        self.assertEqual(run([seat("REVISE")] * 3, twin="neither")["verdict"], "REVISE")
        rec = run([seat("REVISE")] * 3, twin="maybe")
        self.assertEqual((rec["verdict"], rec["minority_report"]["twin"]["self_scoring"]), ("REVISE", None))

    def test_twin_flip_recomputes_dissent(self):
        rec = run([seat("REVISE"), seat("REVISE"), seat("PASS_TO_USER")], twin="holds")
        self.assertEqual(rec["verdict"], "PASS_TO_USER")
        self.assertEqual(sorted(rec["minority_report"]["dissenting_seats"]), ["better-way", "skeptic"])
        self.assertEqual(len(rec["dissent"]), 2)

    def test_twin_does_not_touch_hold(self):
        self.assertEqual(run([seat("HOLD")] * 3, twin="raises")["verdict"], "HOLD")

    def test_hold_stays(self):
        self.assertEqual(run([seat("HOLD", "raises"), seat("HOLD"), seat("HOLD")])["verdict"], "HOLD")


if __name__ == "__main__":
    unittest.main()
