#!/usr/bin/env python3
"""The mid-tier advice states its saving as a dollar range worked from the session's own tokens and the price table."""
import unittest

import test_cost_advice as base  # a module import, so its own tests are not collected a second time
from test_cost_advice import OPUS, SONNET, line, tr

# 30 turns of 10 input, 2,000,000 cache-read and 2,000 output tokens: $31.5015 on claude-opus-5,
# $18.9009 on claude-sonnet-4-6 (dearest mid-tier row) and $6.6006 on claude-sonnet-5-6 (cheapest).
SENTENCE = ("estimated saving $12.60 to $24.90 if the same work had run on a middle model (claude-sonnet-4-6 to claude-sonnet-5-6) "
            "with the same token counts, at list price; not measured for quality")


def rows(model):
    return [line(i, model=model, ctx=2_000_000, out=2000) for i in range(30)]


class MainTierSaving(unittest.TestCase):
    setUp, advise, run_advise = base.Advise.setUp, base.Advise.advise, base.Advise.run_advise

    def full_report(self):
        return tr.build_report(str(self.sess), None, rates=tr.DEFAULT_RATES, project=str(self.project))

    def test_advice_and_lever_state_the_hand_worked_range(self):
        self.assertIn(SENTENCE, self.run_advise(rows(OPUS))["main-tier"]["evidence"])
        report = self.full_report()
        self.assertIn("orchestrator tier: " + SENTENCE, tr.render_text(report))
        self.assertIs(tr.lever_ranking(report)[-1]["estimate"], True)

    def test_mid_tier_session_gets_no_advice_and_no_figure(self):
        self.assertNotIn("main-tier", self.run_advise(rows(SONNET)))
        report = self.full_report()
        self.assertIsNone(report["tier_split"]["main_mid_tier_saving"])

    def test_unknown_model_gives_no_figure_and_says_so(self):
        self.assertNotIn("main-tier", self.run_advise(rows("claude-opus-9")))
        report = self.full_report()
        self.assertIsNone(report["tier_split"]["main_mid_tier_saving"])
        self.assertIn("orchestrator tier: saving UNPRICED", tr.render_text(report))
        self.assertIs(tr.lever_ranking(report)[-1]["estimate"], False)

    def test_no_middle_model_price_gives_no_figure(self):
        only_top = {"claude-opus-5": tr.DEFAULT_RATES["claude-opus-5"]}
        self.assertIsNone(tr.mid_tier_saving({"claude-opus-5": {**tr.ZERO_USAGE, "output_tokens": 1}}, only_top))


if __name__ == "__main__":
    unittest.main()
