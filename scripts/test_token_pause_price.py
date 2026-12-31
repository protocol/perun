#!/usr/bin/env python3
"""The savings of token_report.py against dollars, for both cache lifetimes, with and without pauses that outlive the cache.

After such a pause the whole context is written again, so a smaller context saves the write price there, not the read price; and a compacted context
is written at the price of the session's own cache lifetime. Made-up sessions only. The expected share is worked out in dollars here, from the price
table, not with the report's own functions.
Run: python3 scripts/test_token_pause_price.py
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".claude/skills/agentic-ceo/scripts"))
import token_report as tr  # noqa: E402

PAUSE = {"5m": 12, "1h": 90}  # cache lifetime -> minutes of a pause that outlives it


def session(model, every, cache="5m", n=60, start=60_000, step=8_000):
    """Turns whose context grows by `step`; each `every`th one comes after a pause and writes the whole context again (0 = no pauses)."""
    t, rows = datetime(2026, 1, 1, tzinfo=timezone.utc), []
    for i in range(n):
        again = i == 0 or (every and i % every == 0)
        t += timedelta(minutes=PAUSE[cache] if i and again else 1)
        ctx = start + step * i
        new = ctx if again else step
        rows.append({"type": "assistant", "requestId": f"r{i}", "timestamp": t.isoformat(), "message": {"model": model, "content": [], "usage": {
            "input_tokens": 0, "output_tokens": 1, "cache_creation_input_tokens": new, "cache_creation": {f"ephemeral_{cache}_input_tokens": new},
            "cache_read_input_tokens": ctx - new}}})
    return rows


def report(rows):
    """The report of a session on a machine without settings, with the settings that `--apply` would write as `fix_plan`."""
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}, clear=True):
        path = Path(tmp) / "s.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        r = tr.build_report(str(path), None)
        return {**r, "fix_plan": tr.advise(r, None, None, tmp)["fix_plan"]}


def dollar_share(rows, cache, window, restart):
    """What the same session would have cost less, in dollars without output, when it had compacted at `window` down to `restart`."""
    price = tr.DEFAULT_RATES[rows[0]["message"]["model"]]
    write, read_at = price[f"cache_write_{cache}"], price["cache_read"]
    paid = less = held = last = 0
    for u in (r["message"]["usage"] for r in rows):
        new, read = u["cache_creation_input_tokens"], u["cache_read_input_tokens"]
        paid += new * write + read * read_at
        held, last = held + new + read - last, new + read
        if held > window:
            held, less = restart, less + restart * write
        less += held * write if not read else new * write + (held - new) * read_at
    return (paid - less) / paid


class Pauses(unittest.TestCase):
    def test_the_compaction_share_and_the_advice_follow_the_dollars(self):
        for model in ("claude-opus-5-6", "claude-fable-5-2", "claude-opus-4-8"):
            for cache in PAUSE:
                for every in (0, 6, 20):
                    with self.subTest(model=model, cache=cache, every=every):
                        rows = session(model, every, cache)
                        got = report(rows)
                        ac = got["auto_compact"]
                        want = dollar_share(rows, cache, ac["window"], ac["restart_tokens"])
                        self.assertGreater(ac["compactions"], 0)
                        self.assertAlmostEqual(ac["saving_share_of_main_ie"], want, places=3)
                        self.assertEqual(any(x["lever"].startswith("auto-compact") for x in got["lever_ranking"]), want >= tr.IDLE_LEVER_SAVING)
                        self.assertEqual("autoCompactWindow" in got["fix_plan"], want >= 0)  # over 400K of context, but no window that costs more

    def test_a_long_bash_result_is_paid_again_after_a_pause(self):
        rows = session("claude-opus-5-6", 6, n=13, step=0, start=100_000)
        result = {"type": "user", "timestamp": rows[0]["timestamp"], "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "x" * 50_000}]}}
        rows[0]["message"]["content"] = [{"type": "tool_use", "id": "t", "name": "Bash", "input": {}}]
        # 12 later turns: 10 reads and 2 writes, of 10,000 tokens past the cap; main holds 100,000, which it also wrote once at the start:
        # 10,000 x (0.5 + 2.5) = 30,000 of 100,000 x (0.5 + 3.75) = 425,000, both at the prices the turns paid
        read = 10 * tr.read_price("claude-opus-5-6")
        got = report(rows[:1] + [result] + rows[1:])
        self.assertAlmostEqual(got["tool_results"]["by_tool"]["bash"]["carry_ie_upper"] / got["own_ie"],
                               10_000 * (read + 2 * 1.25) / (100_000 * (read + 3 * 1.25)), places=4)

    def test_the_turn_after_a_long_bash_result_writes_it_to_the_cache(self):
        """30 turns with three results of 30,000 characters. The next turn stores each one, so a cap at 10,000 saves 5,000 tokens at the write price there and
        at the read price in the turns after it."""
        for model in ("claude-opus-5-6", "claude-fable-5-2", "claude-opus-4-8"):
            for cache in PAUSE:
                with self.subTest(model=model, cache=cache):
                    price, rows, saved = tr.DEFAULT_RATES[model], session(model, 0, cache, n=30, start=40_000, step=1_500), 0
                    for i in (21, 12, 3):
                        first, *later = (r["message"]["usage"] for r in rows[i + 1:] if r["type"] == "assistant")
                        first["cache_creation"][f"ephemeral_{cache}_input_tokens"] += 7_500
                        for u in later:
                            u["cache_read_input_tokens"] += 7_500
                        saved += 5_000 * (price[f"cache_write_{cache}"] + len(later) * price["cache_read"])
                        rows[i]["message"]["content"] = [{"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {}}]
                        rows.insert(i + 1, {"type": "user", "timestamp": rows[i]["timestamp"], "message": {"content": [
                            {"type": "tool_result", "tool_use_id": f"t{i}", "content": "x" * 30_000}]}})
                    paid = sum(u["cache_creation"][f"ephemeral_{cache}_input_tokens"] * price[f"cache_write_{cache}"] + u["cache_read_input_tokens"] * price["cache_read"]
                               for u in (r["message"]["usage"] for r in rows if r["type"] == "assistant"))
                    self.assertAlmostEqual(report(rows)["tool_results"]["bash_share_of_session_ie"], saved / paid, places=3)


if __name__ == "__main__":
    unittest.main()
