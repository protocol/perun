#!/usr/bin/env python3
"""Tests for the `arms` rule of growth-analytics/scripts/readout_check.py: did the two arms really differ?"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "growth-analytics", "scripts", "readout_check.py")


def run(control=None, variant=None, live=None, conversions=(212, 260), **extra):
    r = {"arms": {k: {"n": 4000, "conversions": c} for k, c in zip(("control", "variant"), conversions)},
         "run_days": 14, "planned_days": 14, **extra}
    r = {k: v for k, v in r.items() if v is not None}  # None leaves a pre-registration out
    if control is not None:
        r.update(factor="retry", effective={"control": control, "variant": variant})
    if live is not None:
        r["live"] = live
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(r, f)
    o = subprocess.run([sys.executable, SCRIPT, f.name], capture_output=True, text=True)
    os.unlink(f.name)
    return o.returncode, next((ln for ln in o.stdout.splitlines() if " arms: " in ln), ""), o.stdout


class ArmsRule(unittest.TestCase):
    def check(self, rc, start, *needles, **kw):
        got, line, out = run(**kw)
        self.assertEqual(got, rc, out)
        self.assertTrue(line.startswith(start), out)
        for n in needles:
            self.assertIn(n, line)
        return line

    def test_arms_alone_do_not_make_a_readout_conclusive(self):
        self.check(3, "PASS", control={"retry": "off"}, variant={"retry": "on"}, planned_days=None)

    def test_same_factor_value_in_both_arms_fails(self):
        self.check(1, "FAIL", "nothing was compared", control={"retry": "on"}, variant={"retry": "on"})

    def test_factor_differs_all_else_equal_and_live_passes(self):
        self.check(0, "PASS", control={"retry": "off", "idle_s": 60}, variant={"retry": "on", "idle_s": 60}, live={"idle_s": 60})

    def test_another_setting_differs_fails_and_names_it(self):
        self.check(1, "FAIL", "idle_s", control={"retry": "off", "idle_s": 60}, variant={"retry": "on", "idle_s": 90})
        self.check(1, "FAIL", "idle_s", control={"retry": "off"}, variant={"retry": "on", "idle_s": 90})

    def test_constant_not_live_fails(self):
        s = {"idle_s": 900}
        self.check(1, "FAIL", "idle_s", "not the live value", control={"retry": "off", **s}, variant={"retry": "on", **s}, live={"idle_s": 60})
        self.check(1, "FAIL", "idle_s", "not the live value", control={"retry": "off"}, variant={"retry": "on"}, live={"idle_s": 60})

    def test_true_is_not_one(self):
        self.check(0, "PASS", control={"retry": 1}, variant={"retry": True})

    def test_no_new_keys_skips_and_hints_only_on_equal_counts(self):
        self.assertNotIn("same counts", self.check(0, "SKIP"))
        self.check(0, "SKIP", "both arms have the same counts, check that the treatment was applied", conversions=(212, 212))

    def test_partial_keys_skip_and_name_what_is_missing(self):
        self.check(0, "SKIP", "effective", factor="retry")
        self.check(0, "SKIP", "factor", live={"idle_s": 60})

    def test_bad_input_is_an_error(self):
        for kw in ({"control": {"idle_s": 60}, "variant": {"retry": "on"}},
                   {"control": "on", "variant": {"retry": "on"}},
                   {"control": {"retry": "off"}, "variant": {"retry": "on"}, "live": [1]}):
            rc, _, out = run(**kw)
            self.assertEqual(rc, 2, out)
            self.assertTrue(out.startswith("ERROR "), out)


if __name__ == "__main__":
    unittest.main()
