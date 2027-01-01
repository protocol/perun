#!/usr/bin/env python3
"""The main-tier advice with named steps (issue 1779), on made-up session records."""
import os
import re
import unittest
from pathlib import Path
from unittest import mock

import test_cost_advice as base  # shares the made-up transcript builders
from test_cost_advice import OPUS, line, tr


def turns(n, start=0, **kw):
    return [line(start + i, ctx=2_000_000, out=2000, **{"model": OPUS, **kw}) for i in range(n)]


class NamedSteps(unittest.TestCase):
    setUp, settings, run_advise = base.Advise.setUp, base.Advise.settings, base.Advise.run_advise
    advise, lane = base.Advise.advise, base.Advise.lane

    def main_tier(self, rows):
        return self.run_advise(rows).get("main-tier")

    def test_no_named_step_notes_and_lists_the_steps(self):
        got = self.main_tier(turns(30))
        self.assertIn("outside a named step", got["evidence"])
        self.assertIn("estimated saving $", got["evidence"])
        self.assertNotIn("your choice", got["evidence"])
        for step in tr.NAMED_STEPS:
            self.assertIn(step, got["recommendation"])

    def test_planning_only_session_is_silent(self):
        rows = turns(1, tools=["EnterPlanMode"]) + turns(28, 1) + turns(1, 29, tools=["ExitPlanMode"])
        self.assertIsNone(self.main_tier(rows))

    def test_exit_without_enter_credits_the_turns_before_it(self):
        self.assertIsNone(self.main_tier(turns(29) + turns(1, 29, tools=["ExitPlanMode"])))

    def test_staying_on_top_after_the_step_is_noted_and_only_that_part_is_priced(self):
        plan = turns(29) + turns(1, 29, tools=["ExitPlanMode"])
        mixed = self.main_tier(plan + turns(10, 30))
        self.assertIsNone(mixed)  # 10 of 40 turns: below the half share
        got = self.main_tier(turns(9) + turns(1, 9, tools=["ExitPlanMode"]) + turns(30, 10))
        self.assertEqual(got["at_stake_usd"], self.main_tier(turns(30))["at_stake_usd"])

    def test_user_choice_is_kept_and_no_model_is_written(self):
        self.settings({"model": "opus"})
        got = self.run_advise(turns(30))
        self.assertIn("your choice and it stands", got["main-tier"]["evidence"])
        self.assertNotIn("model", self.advise(turns(30))["fix_plan"])

    def test_user_choice_by_environment(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_MODEL": OPUS}):
            self.assertIn("your choice", self.main_tier(turns(30))["evidence"])

    def test_unknown_model_name_is_silent(self):
        for name in ("acme-large-1", "acme-opus-1"):
            self.assertIsNone(self.main_tier(turns(30, model=name)), name)

    def test_doc_lists_the_same_steps(self):
        doc = Path(__file__).resolve().parents[1] / ".claude/skills/agentic-delivery/references/cost-quality-guardrails.md"
        text = re.sub(r"\s+", " ", doc.read_text())
        for step in tr.NAMED_STEPS:
            self.assertIn(step, text)



if __name__ == "__main__":
    unittest.main(defaultTest="NamedSteps")
