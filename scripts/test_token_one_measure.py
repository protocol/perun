#!/usr/bin/env python3
"""The savings list of `token_report.py` has one measure: a cache read costs its model's own price in the saving and in the total it is a share of."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / ".claude/skills/agentic-ceo/scripts"), str(ROOT / "docs/bench/token-levers")]
import overlay  # noqa: E402
import token_report as tr  # noqa: E402


def rows(path, project=None):
    return [(r["lever"], r["saving_ie"], r["share_of_session_ie"]) for r in tr.build_report(str(path), None, project=project)["lever_ranking"] if r["saving_ie"]]


class OneMeasure(unittest.TestCase):
    def test_a_lever_that_counts_a_read_at_another_price_shows(self):
        """The benchmark session, where five levers fire (the trim with a floor of 4%) and both models read at 0.05, against the same session on models without a price row and 0.05 as
        the weight for all: every saving and share is the same. A new lever joins this check when it fires in that session."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}), mock.patch.object(tr, "STARTUP_LEVER_SHARE", 0.04):
            overlay.build(f"{tmp}/fire", False, 130_000)
            real = rows(f"{tmp}/fire/session.jsonl", f"{tmp}/fire/project")
            for p in Path(tmp).rglob("*.jsonl"):
                p.write_text(p.read_text().replace('"claude-', '"acme-'))
            tr.read_price.cache_clear()
            with mock.patch.object(tr, "CACHE_READ_MULT", 0.05):
                same = rows(f"{tmp}/fire/session.jsonl", f"{tmp}/fire/project")
            tr.read_price.cache_clear()
        self.assertEqual((len(real), real), (5, same))

    def test_main_and_lanes_on_models_with_other_read_prices(self):
        """Main reads at 0.025: 200 turns of 190K and 5 rewrites after a 10-minute break. One lane of 300 calls reads 150K a turn at 0.1."""
        def log(path, model, turns):
            t = datetime(2026, 1, 1, tzinfo=timezone.utc)
            with open(path, "w", encoding="utf-8") as fh:
                for i, (read, write, minutes) in enumerate(turns):
                    t += timedelta(minutes=minutes)
                    fh.write(json.dumps({"type": "assistant", "requestId": f"{model}{i}", "timestamp": t.isoformat(), "message": {
                        "id": f"{model}{i}", "model": model, "content": [{"type": "tool_use", "id": f"{model}{i}", "name": "Read", "input": {}}],
                        "usage": {"input_tokens": 0, "cache_read_input_tokens": read, "cache_creation_input_tokens": write, "output_tokens": 1}}}) + "\n")
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(f"{tmp}/s/subagents")
            log(f"{tmp}/s.jsonl", "claude-fable-5-2", [(0, 190_000, 10) if i % 41 == 40 else (190_000, 0, 1) for i in range(205)])
            log(f"{tmp}/s/subagents/agent-1.jsonl", "claude-sonnet-5", [(0, 150_000, 1)] + [(150_000, 0, 1)] * 299)
            got = rows(f"{tmp}/s.jsonl")
        # main 950K x 1.25 + 38M x 0.025 = 2,137,500; lane 187,500 + 44.85M x 0.1 = 4,672,500; pin 950K x (1.25 - 0.025), half of the lane is past call 150
        self.assertEqual(got, [("lower LANE_TOOL_CAP below 150", 2_336_250.0, 0.3431), ("pin main cache to 1h", 1_163_750.0, 0.1709)])


if __name__ == "__main__":
    unittest.main()
