#!/usr/bin/env python3
"""Main and lanes may pay different prices for a cache read: the levers of both sides, and of several sessions, still compare and add up.

Every session is made up in a temp dir. Main: 100K written, ten turns that read it, a 12-minute pause, 100K written again. Lane: 100K written, ten turns that
read it. At a read price of 0.05 the main paid 250,000 + 50,000 and a 1h pin saves 100,000 x 1.2 - 100,000 x 0.75 = 45,000 of it.
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
import spend_hub as hub  # noqa: E402
import token_report as tr  # noqa: E402

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
PIN, CAP = "pin main cache to 1h", "lower LANE_TOOL_CAP below 150"


def turns(tag, model, pause, calls=0, nested=()):
    """The turns of a main thread (`pause`) or of a lane with `calls` tool calls, one a minute; `nested` = consults of the first turn (usage.iterations)."""
    out = []
    for i in range(12 if pause else 11):
        write = i in (0, 11)
        usage = {"input_tokens": 0, "output_tokens": 1, "cache_read_input_tokens": 0 if write else 100_000,
                 "cache_creation": {"ephemeral_5m_input_tokens": 100_000 if write else 0, "ephemeral_1h_input_tokens": 0}}
        if nested and not i:
            usage["iterations"] = [{"type": "message"}, *nested]
        content = [{"type": "tool_use", "id": f"{tag}-{k}", "name": "Grep", "input": {}} for k in range(0 if i else calls)]
        out.append({"type": "assistant", "requestId": f"{tag}{i}", "timestamp": (T0 + timedelta(minutes=i + 12 * (i > 10))).isoformat(),
                    "message": {"model": model, "usage": usage, "content": content}})
    return "".join(json.dumps(x) + "\n" for x in out)


class SessionShare(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.projects = Path(tmp.name)
        cap = mock.patch.object(tr, "shipped_lane_cap", return_value=150)
        cap.start()
        self.addCleanup(cap.stop)

    def session(self, name, main, pause=True, lane=None, calls=0):
        d = self.projects / "acme"
        (d / name / "subagents").mkdir(parents=True)
        (d / f"{name}.jsonl").write_text(turns(name, main, pause))
        if lane:
            (d / name / "subagents" / "agent-1.jsonl").write_text(turns(name + "-lane", lane, False, calls))
        return str(d / f"{name}.jsonl")

    def levers(self, path):
        return [(x["lever"], x["share_of_session_ie"]) for x in tr.build_report(path, None, 5, tr.DEFAULT_RATES)["lever_ranking"] if x["saving_ie"]]

    def test_the_share_is_of_what_the_whole_session_paid(self):
        # the lane paid 125,000 + 50,000 at 0.05: 45,000 of 475,000. Main and lanes on one model, but the lane reads more for each token written
        self.assertEqual(self.levers(self.session("s", "claude-opus-5-6", lane="claude-opus-5-6")), [(PIN, 0.0947)])

    def test_the_bigger_saving_comes_first_when_the_lanes_pay_more_per_read(self):
        # 190 calls: 40/190 of the lane's 125,000 + 100,000 (0.1 on this model) = 47,368 beyond the cap, more than the pin's 45,000; both of 525,000
        self.assertEqual(self.levers(self.session("s", "claude-opus-5-6", lane="claude-opus-4-8", calls=190)), [(CAP, 0.0902), (PIN, 0.0857)])

    def test_the_hub_weighs_each_session_by_what_it_paid(self):
        # pin: 100,000 x 1.225 - 75,000 = 47,500 of 275,000 (reads at 0.025). Lane cap: 45/195 of 225,000 = 51,923 of 225,000 + a main of 225,000
        self.session("a", "claude-fable-5-2")
        self.session("b", "claude-opus-4-8", pause=False, lane="claude-opus-4-8", calls=195)
        with mock.patch.object(tr, "load_settings", return_value=({}, {}, set(), [])), mock.patch.object(tr, "user_config_dir", return_value="/nowhere"):
            got = hub.build(str(self.projects), T0 - timedelta(days=1), 5, 20, None)["waste"]["levers"]
        self.assertEqual([(x["lever"], round(x["share"], 3)) for x in got], [("lower LANE_TOOL_CAP", 0.072), ("pin main cache", 0.066)])

    def test_a_consult_that_reads_the_cache_is_part_of_what_main_paid(self):
        # the consult reads 4,000,000 tokens at 0.025 = 100,000 on top of 300,000: 45,000 of 400,000
        consult = {"type": "advisor_message", "model": "claude-fable-5-2", "input_tokens": 0, "output_tokens": 1, "cache_read_input_tokens": 4_000_000}
        rows = [json.loads(x) for x in turns("s", "claude-opus-5-6", True, nested=[consult]).splitlines()]
        ts = tr.extract_turns(rows)
        ie = tr.own_ie(tr.sum_turns(ts)["input_equivalent"], ts)
        self.assertEqual(tr.idle_rewrites(ts, ie)["idle_rewrite_saving_share_of_main_ie"], 0.1125)
        # window 60K, restart 20K: the ten reads and the two writes of 100K replay as 20K each, minus 1.25 x 20,000 per compaction
        saved = tr.compact_saving(ts, ie, window=60_000, restart=20_000)
        self.assertEqual(saved["saving_share_of_main_ie"], round((2 * 1.25 * 80_000 + 10 * 0.05 * 80_000 - 25_000 * saved["compactions"]) / 400_000, 4))

    def test_one_read_price_changes_nothing(self):
        r = tr.build_report(self.session("s", "acme-model", lane="acme-model", calls=190), None, 5, tr.DEFAULT_RATES)
        self.assertEqual([(x["lever"], x["saving_ie"]) for x in r["lever_ranking"]], [(CAP, 47_368.42), (PIN, 40_000.0)])
        self.assertEqual(r["own_ie"], r["main"]["input_equivalent"] + r["subagents_totals"]["input_equivalent"])


if __name__ == "__main__":
    unittest.main()
