#!/usr/bin/env python3
"""Veche verdict meanings: every seat prompt (first round and critique) defines HOLD, REVISE and PASS_TO_USER; a HOLD
whose own option scores favour a non-do-nothing option is kept but flagged in verdict_basis. Stdlib only, stub seats, no model calls."""
import json, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SK = ROOT / ".claude/skills/idea-critic/scripts"
MEANINGS = ("HOLD = do not recommend the claim", "REVISE = recommend it only with the changes your claims name",
            "PASS_TO_USER = recommend it as stated, with any dissent recorded")
NOTE = "voted HOLD yet scored"
KILL = "M below 5 by day 30"
# the stub saves the prompt it reads (argv[3] names the file), then answers with its verdict (argv[1]) and scores (argv[2] = go score)
FAKE = '''import sys, json
p = sys.stdin.read(); verdict, go, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
open(out, "w").write(p)
if "STAGE: CRITIQUE" in p: print(json.dumps({"verdict": verdict, "attacks": [], "ranking": []})); sys.exit()
print(json.dumps({"verdict": verdict, "claims": [], "would_change_it": "w", "kill_criterion": "%s",
                  "objection": {"scenario": "s", "bad_outcome": "b", "existing_check": "none", "why_it_misses": "m"},
                  "scores": {"go": {"impact": go}, "do-nothing": {"impact": 5 - go}}}))
''' % KILL


def run(verdicts, go):
    """Run veche with one stub seat per verdict; return (record, [prompt text per seat file])."""
    d = Path(tempfile.mkdtemp())
    (d / "fake.py").write_text(FAKE)
    cmd = []
    for i, v in enumerate(verdicts):
        cmd += ["--cmd", f"{sys.executable} {d / 'fake.py'} {v} {go} {d / f'p{i}.txt'}"]
    r = subprocess.run([sys.executable, str(SK / "veche.py"), *cmd, "--claim", "c", "--steelman", "s", "--root", str(d),
                        "--review-date", "2030-01-31", "--option", "go", "--criteria", "impact:1"], capture_output=True, text=True)
    return json.loads(r.stdout), [p.read_text() for p in sorted(d.glob("p*.txt"))]


class VerdictMeanings(unittest.TestCase):
    def test_every_seat_prompt_defines_the_three_verdicts(self):
        _, prompts = run(["HOLD", "HOLD"], 5)
        self.assertEqual(len(prompts), 2)
        for p in prompts:
            for m in MEANINGS:
                self.assertIn(m, p)

    def test_critique_prompt_defines_the_three_verdicts(self):
        _, prompts = run(["HOLD", "PASS_TO_USER"], 5)  # seats disagree, so the critique stage runs
        crit = [p for p in prompts if "STAGE: CRITIQUE" in p]
        self.assertTrue(crit)
        for m in MEANINGS:
            self.assertIn(m, crit[0])

    def test_hold_that_scores_a_real_option_first_is_flagged_not_changed(self):
        rec, _ = run(["HOLD", "HOLD", "HOLD"], 5)
        self.assertEqual((rec["verdict"], rec["decision"]), ("HOLD", "go"))
        self.assertIn(NOTE, rec["verdict_basis"])

    def test_hold_with_do_nothing_first_gets_no_note(self):
        rec, _ = run(["HOLD", "HOLD", "HOLD"], 0)
        self.assertEqual((rec["verdict"], rec["decision"]), ("HOLD", "do-nothing"))
        self.assertNotIn(NOTE, rec["verdict_basis"])

    def test_definitions_do_not_drift_from_skill_md(self):
        skill = (ROOT / ".claude/skills/idea-critic/SKILL.md").read_text()
        act = next(l for l in skill.splitlines() if l.startswith("6. **Act.**"))
        self.assertIn("`HOLD`: do not recommend it", act)
        sys.path.insert(0, str(SK))
        import veche
        self.assertIn("HOLD = do not recommend the claim", veche.CONTRACT)
        self.assertIn("HOLD = do not recommend the claim", veche.CRITIQUE)


if __name__ == "__main__":
    unittest.main()
