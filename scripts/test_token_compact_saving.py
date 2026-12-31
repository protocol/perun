#!/usr/bin/env python3
"""Tests for token_report.py `compact_saving` (auto-compact counterfactual, `auto_compact` in --json, ranked as a lever).

Synthetic context sizes only; the saving is hand-computed from the documented formula.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import token_report as tr  # noqa: E402
from test_token_lever_rank import rep  # noqa: E402


def turns(ctxs):
    """Main-turn dicts whose context (input + cache_read) equals each size."""
    return [{"timestamp": 1, "model": "m", "input_tokens": 0, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": c} for c in ctxs]


class CompactSaving(unittest.TestCase):
    def test_no_compaction_needed(self):
        r = tr.compact_saving(turns([50_000, 90_000, 150_000, 200_000]), 1000.0)
        self.assertEqual((r["skipped"], r["compactions"], r["saving_ie_upper"]), ("never passes window", 0, 0.0))

    def test_already_compacting_session_is_skipped(self):
        r = tr.compact_saving(turns([100_000, 300_000, 500_000, 120_000, 200_000]), 1000.0)
        self.assertEqual((r["skipped"], r["compactions"], r["saving_ie_upper"]), ("already compacts", 0, 0.0))

    def test_growth_case_hand_computed(self):
        # ctx 100k..550k step 50k, window 200k, restart 30k: simulated 100,150,200,30,80,130,180,30,80,130 (k).
        # sum(observed - simulated) = 2140k -> 0.1x = 214000; minus 2 compactions x 1.25 x 30000 = 75000.
        r = tr.compact_saving(turns(range(100_000, 600_000, 50_000)), 1_000_000.0, window=200_000, restart=30_000)
        self.assertEqual((r["compactions"], r["saving_ie_upper"], r["skipped"]), (2, 139_000.0, None))
        self.assertEqual(r["saving_share_of_main_ie"], 0.139)

    def test_partial_drop_cannot_push_simulated_context_negative(self):
        # 500k -> 260k is a 48% drop (not "already compacts"); simulated 100,30,80,30,30(clamped, not -210),40 (k) -> 137000 - 75000.
        r = tr.compact_saving(turns([100_000, 250_000, 300_000, 500_000, 260_000, 270_000]), 1_000_000.0, window=200_000, restart=30_000)
        self.assertEqual((r["compactions"], r["saving_ie_upper"], r["skipped"]), (2, 62_000.0, None))

    def test_empty_and_synthetic_and_iter_turns_ignored(self):
        self.assertEqual(tr.compact_saving([], 0)["skipped"], "never passes window")
        junk = [{**t, "iter": True} for t in turns([900_000])] + [{**t, "model": "<synthetic>"} for t in turns([900_000])]
        self.assertEqual(tr.compact_saving(junk, 1.0)["compactions"], 0)

    def test_feeds_ranking_and_lever_line(self):
        ac = tr.compact_saving(turns(range(100_000, 600_000, 50_000)), 400_000.0, window=200_000, restart=30_000)
        r = {**rep(pin=30_000, main_ie=400_000), "auto_compact": ac}
        r["lever_ranking"] = tr.lever_ranking(r)
        self.assertEqual([x["lever"] for x in r["lever_ranking"]], ["auto-compact at 200000", "pin main cache to 1h"])
        text = "\n".join(tr._gap_tier_lines(r))
        self.assertIn("Lever: auto-compact the main thread at 200000 tokens", text)
        self.assertIn("`/autocompact 200k`", text)
        self.assertNotIn("skip if", text)
        self.assertIn("quality lost to compaction is not modelled", text)

    def test_below_threshold_does_not_fire(self):
        ac = tr.compact_saving(turns(range(100_000, 600_000, 50_000)), 1e9)
        self.assertEqual(tr.lever_ranking({**rep(), "auto_compact": ac}), [])


class RankingEndToEnd(unittest.TestCase):
    def test_build_report_orders_levers_by_saving(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "s.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                for i in range(50):  # 10-minute gaps, 5000 fresh 5m-write tokens per turn, context growing 10k per turn from 20k
                    usage = {"input_tokens": 0, "cache_creation_input_tokens": 5000, "cache_read_input_tokens": 15_000 + 10_000 * i, "output_tokens": 1}
                    fh.write(json.dumps({"type": "assistant", "timestamp": f"2026-01-01T{i // 6:02d}:{i % 6 * 10:02d}:00Z", "requestId": f"r{i}",
                                         "apiBlockIndex": 0, "message": {"usage": usage, "content": []}}) + "\n")
            rep_ = tr.build_report(path, None)
        rank = rep_["lever_ranking"]
        self.assertEqual([x["lever"] for x in rank], ["auto-compact at 200000", "pin main cache to 1h"])
        self.assertGreater(rank[0]["saving_ie"], rank[1]["saving_ie"])
        self.assertEqual((rep_["auto_compact"]["compactions"], rep_["auto_compact"]["restart_tokens"]), (2, 50_000))
        self.assertIn("Top levers", tr.render_text(rep_))


def write_session(path, ctxs, field, extra=()):
    """Main-transcript fixture carrying each context in `field` (cache_read or cache_creation_input_tokens), plus raw `extra` lines."""
    with open(path, "w", encoding="utf-8") as fh:
        for i, c in enumerate(ctxs):
            usage = {"input_tokens": 0, field: c, "output_tokens": 1}
            fh.write(json.dumps({"type": "assistant", "timestamp": f"2026-01-01T00:{i:02d}:00Z", "requestId": f"r{i}",
                                 "apiBlockIndex": 1, "message": {"usage": usage, "content": []}}) + "\n")
        for line in extra:
            fh.write(json.dumps(line) + "\n")


class ContextSources(unittest.TestCase):
    CTX = list(range(100_000, 600_000, 50_000))

    def auto(self, field, extra=()):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "s.jsonl")
            write_session(path, self.CTX, field, extra)
            return tr.build_report(path, None)["auto_compact"]

    def test_context_in_cache_writes_counts_at_the_write_price(self):
        # the same context sizes, so the same 2 compactions to 120K; 1,350K fewer tokens at 1.25 or at 0.1, minus 2 x 150,000
        w, r = self.auto("cache_creation_input_tokens"), self.auto("cache_read_input_tokens")
        self.assertIsNone(w["skipped"])
        self.assertEqual((w["compactions"], w["saving_ie_upper"]), (2, 1_387_500.0))
        self.assertEqual((r["compactions"], r["saving_ie_upper"]), (2, -165_000.0))

    def test_duplicate_request_and_sidechain_lines_do_not_change_result(self):
        base = self.auto("cache_read_input_tokens")
        dupe = {"type": "assistant", "timestamp": "2026-01-01T00:01:00Z", "requestId": "r1", "apiBlockIndex": 0,
                "message": {"usage": {"input_tokens": 0, "cache_read_input_tokens": 900_000, "output_tokens": 1}, "content": []}}
        side = {**dupe, "requestId": "side", "apiBlockIndex": 1, "isSidechain": True}
        self.assertEqual(self.auto("cache_read_input_tokens", [dupe, side]), base)


def compacting(cycle, rounds, boundary=True, trigger="auto"):
    """Transcript lines of a session that answers with each context in `cycle`, then compacts, `rounds` times."""
    out = []
    for n in range(rounds):
        for k, c in enumerate(cycle):
            i = n * len(cycle) + k
            out.append({"type": "assistant", "timestamp": f"2026-01-01T{i // 60:02d}:{i % 60:02d}:00Z", "requestId": f"r{i}", "apiBlockIndex": 0,
                        "message": {"model": "claude-opus-5-5", "usage": {"input_tokens": 0, "cache_read_input_tokens": c, "output_tokens": 1}, "content": []}})
        if boundary:
            out.append({"type": "system", "subtype": "compact_boundary", "isSidechain": False, "content": "Conversation compacted",
                        **({"compactMetadata": {"trigger": trigger}} if trigger else {})})
    return out


class MeasuredRestart(unittest.TestCase):
    """A compaction is seen by its boundary line and the restart size is measured, never assumed."""

    def report(self, lines, max_keep=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "s.jsonl")
            Path(path).write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
            r = tr.build_report(path, None, max_keep=max_keep)
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}):
                return r, tr.advise(r, None, None, tmp)

    def rule(self, advice):
        return next((a for a in advice["advice"] if a["id"] == "compact-window"), None)

    def test_two_answers_between_compactions_fires_the_rule_and_no_200k_lever(self):
        r, a = self.report(compacting([164_000, 166_000], 60))
        self.assertEqual((r["auto_compact"]["skipped"], r["auto_compact"]["observed"]), ("already compacts", 59))
        self.assertIn("59 automatic compactions, 2 answers apart (median): each starts at about 166000 tokens and leaves 164000", self.rule(a)["evidence"])
        self.assertIn("/autocompact 400k", self.rule(a)["recommendation"])
        self.assertNotIn("autoCompactWindow", a["fix_plan"])

    def test_restart_above_the_old_window_never_gets_the_200k_lever(self):
        r, a = self.report(compacting([229_000 + 3_545 * k for k in range(12)], 60))
        self.assertFalse([x for x in r["lever_ranking"] if x["lever"].startswith("auto-compact")])
        self.assertIn("/autocompact 550k", self.rule(a)["recommendation"])
        self.assertNotIn("200000 window", tr.render_text(r))
        self.assertNotIn("autoCompactWindow", a["fix_plan"])

    def test_control_without_a_compaction_keeps_its_lever(self):
        r, a = self.report(compacting([40_000 + 3_000 * k for k in range(120)], 1, boundary=False))
        self.assertEqual((r["auto_compact"]["restart_tokens"], r["auto_compact"]["compactions"], r["auto_compact"]["observed"]), (70_000, 2, 0))
        self.assertEqual((r["lever_ranking"][0]["lever"], a["fix_plan"]["autoCompactWindow"], self.rule(a)), ("auto-compact at 200000", 200_000, None))

    def test_window_that_fits_stays_silent(self):
        _, a = self.report(compacting([119_000 + 13_000 * k for k in range(12)], 5))  # starts at 262K, what a 300K window gives
        self.assertIsNone(self.rule(a))
        _, a = self.report(compacting([85_000 + 7_200 * k for k in range(12)], 5))  # starts at 164K, what a 200K window gives
        self.assertIsNone(self.rule(a))

    def test_compactions_the_window_did_not_start_stay_silent(self):
        for cycle, how in (([90_000, 120_000], "manual"), ([40_000, 120_000], "manual"), ([30_000, 68_000], "auto")):
            r, a = self.report(compacting(cycle, 9, trigger=how))  # by hand, by hand, a small window that leaves room
            self.assertEqual((r["auto_compact"]["observed"], r["auto_compact"]["automatic"], self.rule(a)), (8, 8 * (how == "auto"), None))

    def test_a_boundary_line_without_a_trigger_counts_as_automatic(self):
        self.assertIn("8 automatic compactions", self.rule(self.report(compacting([164_000, 166_000], 9, trigger=None))[1])["evidence"])

    def test_compactions_far_apart_stay_silent(self):
        _, a = self.report(compacting([110_000 + 500 * k for k in range(113)], 4))  # 300K would cost about a quarter more per answer
        self.assertIsNone(self.rule(a))

    def test_18_answers_apart_still_fires(self):
        _, a = self.report(compacting([141_000 + 1_470 * k for k in range(18)], 6))  # at this distance the replays still favour the larger window
        self.assertIn("/autocompact 350k", self.rule(a)["recommendation"])

    def test_lean_reader_sees_the_same_compactions(self):
        lines = compacting([164_000, 166_000], 5, trigger="manual")
        self.assertEqual(self.report(lines)[0]["auto_compact"], self.report(lines, max_keep=10**8)[0]["auto_compact"])

    def test_only_the_main_threads_first_real_answer_is_marked(self):
        lines = compacting([164_000, 166_000], 2)
        side = {"type": "system", "subtype": "compact_boundary", "isSidechain": True}
        fake = {"type": "assistant", "timestamp": "2026-01-01T00:01:30Z", "requestId": "x", "message": {"model": "<synthetic>", "usage": {"input_tokens": 0}, "content": []}}
        again = {**lines[3], "apiBlockIndex": 1}  # an answer is written as several lines; the mark must survive the second
        got = tr.extract_turns([lines[0], side, *lines[1:3], fake, lines[3], again, *lines[4:]], main=True)
        self.assertEqual([t["model"] != "<synthetic>" and t.get("compacted", False) for t in got], [False, False, False, "auto", False])

    def test_a_helpers_transcript_is_marked_too(self):
        """A helper's transcript has only sidechain lines; its compaction ends the carry of a big tool result as in the main session."""
        lines = [{**x, "isSidechain": True} for x in compacting([90_000, 95_000], 2)]
        self.assertEqual([x.get("compacted") for x in tr.extract_turns(lines)], [x.get("compacted") for x in tr.extract_turns(compacting([90_000, 95_000], 2), main=True)])
        self.assertIn("auto", [x.get("compacted") for x in tr.extract_turns(lines)])

    def test_resumed_session_with_a_high_start_gets_no_window_above_the_usual(self):
        self.assertEqual(tr.compact_saving(turns([450_000, 460_000]), 1.0)["window"], 300_000)

    def test_session_that_starts_too_full_gets_no_window(self):
        r, a = self.report(compacting(range(230_000, 510_000, 3_500), 1, boundary=False))
        self.assertEqual(r["auto_compact"]["skipped"], tr.TOO_FULL)
        self.assertFalse([x for x in r["lever_ranking"] if x["lever"].startswith("auto-compact")])
        self.assertNotIn("autoCompactWindow", a["fix_plan"])
        self.assertNotIn("/autocompact", next(x for x in a["advice"] if x["id"] == "ctx-window")["recommendation"])

    def test_a_part_without_a_compaction_asks_the_whole_file(self):
        whole = turns([60_000, 166_000, 60_000, 250_000, 300_000])
        got = [tr.compact_saving(whole[3:], 1.0, whole=w) for w in (whole, None)]
        self.assertEqual([(x["window"], x["skipped"]) for x in got], [(200_000, None), (300_000, tr.TOO_FULL)])

    def test_distance_is_between_the_automatic_compactions(self):
        one = compacting([164_000, 165_000], 1, trigger="manual") + compacting([164_000, 165_000, 165_500, 166_000], 1)
        lines = [{**x, **({"timestamp": f"2026-01-01T{i // 60:02d}:{i % 60:02d}:00Z", "requestId": f"q{i}"} if x["type"] == "assistant" else {})}
                 for i, x in enumerate(one * 4)]
        self.assertIn("6 answers apart", self.rule(self.report(lines)[1])["evidence"])

    def test_metadata_of_another_shape_does_not_stop_the_report(self):
        lines = [{**x, "compactMetadata": ["auto"]} if x["type"] == "system" else x for x in compacting([164_000, 166_000], 9)]
        self.assertIsNotNone(self.rule(self.report(lines)[1]))

    def test_best_window(self):
        self.assertEqual([tr.best_window(x) for x in (0, 85_000, 100_000, 117_000, 144_000, 164_000, 229_000, 950_000)],
                         [200_000, 200_000, 250_000, 300_000, 350_000, 400_000, 550_000, 1_000_000])


class TieOrder(unittest.TestCase):
    def test_equal_savings_keep_declared_order(self):
        # pin, compact and tail all save 100 input-eq: sorted() is stable, so the order is pin, compact, tail.
        ac = {"window": 200_000, "saving_ie_upper": 100.0, "saving_share_of_main_ie": 0.1}
        r = tr.lever_ranking({**rep(pin=100, tail=100), "auto_compact": ac})
        self.assertEqual([x["lever"] for x in r], ["pin main cache to 1h", "auto-compact at 200000", "lower LANE_TOOL_CAP below 250"])


class OwnReadPrice(unittest.TestCase):
    """The auto-compact and the 1h-pin saving count a cache read at the price of each turn's model, and their share is of the same turns at those prices."""

    def on(self, model, ts):
        for t in ts:
            t["model"] = model
        return ts, tr.own_ie(tr.sum_turns(ts)["input_equivalent"], ts)

    def test_a_compaction_that_pays_on_one_model_loses_on_another(self):
        got = {m: tr.compact_saving(*self.on(m, turns([100_000, 200_000, 300_000, 400_000])), window=200_000, restart=30_000)
               for m in ("acme-model", "claude-opus-4-8", "claude-opus-5-6", "claude-opus-5-6-20261201")}
        # 540K fewer tokens read, 37,500 paid for the rewrite: 54,000 - 37,500 of 100,000 at 0.1; 27,000 - 37,500 of 50,000 at 0.05
        self.assertEqual({m: (a["saving_share_of_main_ie"], a["saving_ie_upper"]) for m, a in got.items()},
                         {"acme-model": (0.165, 16_500.0), "claude-opus-4-8": (0.165, 16_500.0), "claude-opus-5-6": (-0.21, -10_500.0),
                          "claude-opus-5-6-20261201": (-0.21, -10_500.0)})

    def test_the_pin_bound_is_not_below_the_real_saving(self):
        day = datetime(2026, 1, 1, tzinfo=timezone.utc)
        shares = {}
        for m in ("acme-model", "claude-opus-5-6"):
            ts, _ = self.on(m, turns([0, 0, 100_000]))
            for t, minute in zip(ts, (0, 10, 11)):
                t["timestamp"] = day + timedelta(minutes=minute)
            ts[1]["cache_write_5m"] = 100_000
            shares[m] = tr.idle_rewrites(ts, tr.own_ie(tr.sum_turns(ts)["input_equivalent"], ts))["idle_rewrite_saving_share_of_main_ie"]
        # 115,000 of 135,000 at 0.1; 120,000 of 130,000 at 0.05
        self.assertEqual(shares, {"acme-model": 0.8519, "claude-opus-5-6": 0.9231})


if __name__ == "__main__":
    unittest.main()
