#!/usr/bin/env python3
"""token_report.py --rates: the savings use the cache-read price of the caller's own list, for that report only.

One made-up session: 100K written, ten turns that read it, a 12-minute pause, 100K written again. A 1h pin saves 100,000 x (1.25 - read price) - 75,000 of
the 250,000 + 1,000,000 x read price that the session paid.
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
import token_report as tr  # noqa: E402

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


class OwnPriceList(unittest.TestCase):
    def pin(self, model, rates=None):
        """The pin's share of what main paid, from the command line's --json."""
        with tempfile.TemporaryDirectory() as tmp:
            rows = [{"type": "assistant", "requestId": f"r{i}", "timestamp": (T0 + timedelta(minutes=i + 12 * (i > 10))).isoformat(),
                     "message": {"model": model, "usage": {"input_tokens": 0, "output_tokens": 1, "cache_read_input_tokens": 0 if i in (0, 11) else 100_000,
                                                           "cache_creation": {"ephemeral_5m_input_tokens": 100_000 if i in (0, 11) else 0}}}} for i in range(12)]
            session, card = Path(tmp) / "s.jsonl", Path(tmp) / "rates.tsv"
            session.write_text("".join(json.dumps(r) + "\n" for r in rows))
            card.write_text(rates or "")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(tr.main(["--session", str(session), "--json", *(["--rates", str(card)] if rates else [])]), 0)
            return json.loads(out.getvalue())["idle_rewrites"]["idle_rewrite_saving_share_of_main_ie"]

    def test_the_savings_use_the_callers_list_and_only_in_that_report(self):
        card = "claude-opus-5-6\t5\t6.25\t10\t0.5\t25\n"  # reads at 0.1; the built-in row says 0.05
        self.assertEqual([self.pin("claude-opus-5-6"), self.pin("claude-opus-5-6", card), self.pin("claude-opus-5-6")], [0.15, 0.1143, 0.15])

    def test_a_row_prices_ids_that_start_with_it_and_a_missing_or_free_row_falls_back(self):
        card = "acme.claude-opus-5-6\t4\t5\t8\t0.2\t20\nclaude-haiku-4-5\t0\t0\t0\t0\t0\n"
        self.assertEqual([self.pin(m, card) for m in ("acme.claude-opus-5-6-v1:0", "claude-opus-5-6", "claude-haiku-4-5", "acme-other")],
                         [0.15, 0.15, 0.1143, 0.1143])


if __name__ == "__main__":
    unittest.main()
