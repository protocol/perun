#!/usr/bin/env python3
"""The built-in rate table of `token_report.py` knows the current models, and an unpriced one says how to go on.

Synthetic usage only. One turn with all five token kinds (1M input, 2M 5-minute write, 3M 1-hour write,
4M cache read, 5M output), so a wrong or swapped rate changes the sum.
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
import spend_hub  # noqa: E402
import token_report as tr  # noqa: E402

M = 1_000_000
TURN = {"input_tokens": M, "cache_write_5m": 2 * M, "cache_write_1h": 3 * M, "cache_read": 4 * M, "output_tokens": 5 * M}
# USD: input + 2 * write5m + 3 * write1h + 4 * read + 5 * output
EXPECTED = {
    "claude-opus-5-6": 4 + 10 + 24 + 0.8 + 100,
    "claude-sonnet-5-6": 2 + 5 + 12 + 0.4 + 50,
    "claude-fable-5-2": 8 + 20 + 48 + 0.8 + 200,
}
INVENTED = "claude-acme-9-9"
URL = "https://platform.claude.com/docs/en/about-claude/pricing"
RETIRED = {"claude-opus-4-1", "claude-opus-4", "claude-sonnet-4"}  # no rate row on purpose; a date suffix is fine


def priced(model):
    return tr.price({model: tr.sum_turns([{**tr.ZERO_USAGE, **TURN}])}, tr.DEFAULT_RATES)


def session(d, models):
    path = Path(d) / "s.jsonl"
    path.write_text("".join(json.dumps({
        "type": "assistant", "requestId": f"r{i}", "timestamp": "2026-03-01T10:00:00Z",
        "message": {"model": m, "usage": {"input_tokens": 10, "output_tokens": 10}, "content": []}}) + "\n"
        for i, m in enumerate(models)))
    return str(path)


class CurrentRates(unittest.TestCase):
    def test_current_models_are_priced_exactly_with_and_without_a_date_suffix(self):
        for model, usd in EXPECTED.items():
            for name in (model, model + "-20261224"):
                with self.subTest(name):
                    self.assertEqual(priced(name), (round(usd, 4), []))
        self.assertEqual(priced(INVENTED), (None, [INVENTED]))  # still never guessed

    def test_every_report_with_an_unpriced_model_says_once_how_to_go_on(self):
        for models in ([INVENTED], [INVENTED, "claude-opus-5-6"]):
            with self.subTest(models=models), tempfile.TemporaryDirectory() as d:
                path = session(d, models)
                reports = {
                    "session": tr.render_text(tr.build_report(path, None, 5, tr.DEFAULT_RATES)),
                    "rollup": tr.render_rollup(tr.build_rollup(d, None), 5),
                    "hub": spend_hub.render(spend_hub.build(Path(d), tr.parse_timestamp("2026-01-01"), 5, 5, None)),
                }
                for name, text in reports.items():
                    with self.subTest(name):
                        self.assertEqual((text.count(URL), text.count("--rates")), (1, 1), text)
                        self.assertIn(INVENTED, text)
        with tempfile.TemporaryDirectory() as d:  # fully priced: no hint
            text = tr.render_text(tr.build_report(session(d, ["claude-opus-5-6"]), None, 5, tr.DEFAULT_RATES))
        self.assertNotIn(URL, text)
        with tempfile.TemporaryDirectory() as d:  # a turn with no model id: no rate row can price it
            text = tr.render_text(tr.build_report(session(d, [None]), None, 5, tr.DEFAULT_RATES))
        self.assertIn("UNPRICED", text)
        self.assertNotIn(URL, text)

    def test_every_model_id_named_in_the_repository_texts_has_a_rate_row(self):
        files = subprocess.run(["git", "ls-files", "-z", "--", "README.md", ":(glob)docs/*.md", ":(glob).claude/**/*.md"],
                               cwd=ROOT, capture_output=True, check=True, text=True).stdout.split("\0")
        pattern = r"claude-(?:opus|sonnet|haiku|fable)-\d{1,2}(?:-\d{1,2}(?!\d))?(?:-\d{8})?(?!\d)"
        self.assertEqual(re.findall(pattern, "claude-sonnet-4-20250514"), ["claude-sonnet-4-20250514"])
        named = {m for f in files if f for m in re.findall(pattern, (ROOT / f).read_text(encoding="utf-8"))}
        self.assertTrue(named, "no model id found: the scan is broken")
        self.assertEqual(sorted(m for m in named if re.sub(r"-\d{8}$", "", m) not in RETIRED and priced(m)[0] is None), [],
                         "add a rate row, or add the id to RETIRED if the model is retired")

    def test_the_tips_page_points_to_the_table_for_cache_read_prices(self):
        text = (ROOT / "docs/token-cost-tips.md").read_text(encoding="utf-8")
        for price in {round(r["cache_read"] / r["input_tokens"], 4) for r in tr.DEFAULT_RATES.values()} - {0.1}:
            self.assertNotIn(f"{price:g}x", text, "a second list of prices stays behind when a model is added")
        self.assertNotIn("0.1 cache-read weight", text)  # the savings use each model's own price


if __name__ == "__main__":
    unittest.main()
