#!/usr/bin/env python3
"""Fixture tests for weekly_receipt.py. Offline; fictional data only."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["PERUN_VALUE_LINE"] = "off"  # a developer's own review record must not reach these tests

ROOT = Path(__file__).resolve().parent.parent
RECEIPT = ROOT / ".claude/skills/agentic-ceo/scripts/weekly_receipt.py"
SESSION = ROOT / ".claude/skills/agentic-ceo/scripts/fixtures/token/session.jsonl"
TOKEN = ROOT / ".claude/skills/agentic-ceo/scripts/token_report.py"


def receipt(*args):
    return subprocess.run([sys.executable, str(RECEIPT), *args], capture_output=True, text=True).stdout


def git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", *a],
                   check=True, capture_output=True)

spec = importlib.util.spec_from_file_location("weekly_receipt", RECEIPT)
wr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wr)


def pulls(n, hours, minutes):
    """`n` search items, each merged `minutes` after it was opened, `hours` ago."""
    at = datetime.now(timezone.utc) - timedelta(hours=hours)
    iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    return [{"number": i, "created_at": iso(at - timedelta(minutes=minutes)), "pull_request": {"merged_at": iso(at)}}
            for i in range(n)]


class GitHub:
    """Offline stand-in for `pipeline_hub.gh_get`. `now` / `before`: {"pulls": [...], "success": n, ...} per window;
    a value that is an exception is raised. `calls` keeps (path, params)."""

    def __init__(self, now, before):
        self.data, self.calls = (now, before), []

    def __call__(self, path, params=None):
        self.calls.append((path, params))
        search = path == "/search/issues"
        end = params["q" if search else "created"].split("..")[1]
        recent = datetime.now(timezone.utc) - datetime.fromisoformat(end.replace("Z", "+00:00")) < timedelta(days=1)
        d = self.data[0 if recent else 1]
        v = d.get("pulls" if search else params["status"], [] if search else 0)
        if isinstance(v, BaseException):
            raise v
        if not search:
            return {"total_count": v}
        page = v[(params["page"] - 1) * 100:params["page"] * 100]
        return {"total_count": d.get("total", len(v)), "incomplete_results": d.get("incomplete", False), "items": page}


class Card(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        git(self.d, "init", "-q")
        git(self.d, "remote", "add", "origin", "https://github.com/acme/widgets.git")

    def card(self, get, days=7, session=None):
        a = wr.argparse.Namespace(days=days, repo=str(self.d), session=session, baseline=None, spend=None,
                                  findings=None, holds=None)
        return {ln.split(":")[0]: ln for ln in wr.card(a, get).splitlines()}

    def merge(self, subject="Merge pull request #7 from acme/a"):
        git(self.d, "commit", "-q", "--allow-empty", "-m", subject)

    def test_values_next_to_the_window_before(self):
        get = GitHub({"pulls": pulls(14, 1, 52), "success": 15, "failure": 3, "timed_out": 1},
                     {"pulls": pulls(34, 200, 56), "success": 38, "failure": 9})
        out = self.card(get)
        self.assertEqual(out["PRs landed"], "PRs landed:         14 (7 days before: 34)   "
                         "[source: GitHub, acme/widgets, all authors, any target branch]")
        self.assertEqual(out["PR lead time"], "PR lead time:       52m00s median, opened to merged "
                         "(7 days before: 56m00s)   [source: the same pull requests]")
        self.assertEqual(out["Gate pass rate"], "Gate pass rate:     79%, 15 of 19 finished runs on pull requests "
                         "(7 days before: 81%, 38 of 47)   [source: GitHub Actions]")
        runs = [q for p, q in get.calls if p == "/repos/acme/widgets/actions/runs"]
        self.assertEqual({(q["event"], q["per_page"], q["status"]) for q in runs},
                         {("pull_request", 1, s) for s in ("success", "failure", "timed_out")})
        self.assertTrue(all(q["q"].startswith("repo:acme/widgets is:pr is:merged merged:")
                            for p, q in get.calls if p == "/search/issues"))

    def test_windows_are_days_long_and_do_not_overlap(self):
        get = GitHub({}, {})
        out = self.card(get, days=30)
        self.assertIn("(30 days before: 0)", out["PRs landed"])
        spans = sorted({q["created"] for p, q in get.calls if "created" in q})
        (a1, b1), (a0, b0) = [[datetime.fromisoformat(t.replace("Z", "+00:00")) for t in s.split("..")] for s in spans]
        self.assertEqual((b0 - a0, a0 - a1, a0 - b1), (timedelta(30), timedelta(30), timedelta(seconds=1)))
        self.assertEqual({q["q"].split("merged:")[-1] for p, q in get.calls if "q" in q}, set(spans))

    def test_windows_are_utc_in_any_time_zone(self):
        get = GitHub({}, {})
        self.addCleanup(time.tzset)  # runs after the patch below is undone
        with mock.patch.dict(os.environ, TZ="Asia/Tokyo"):
            time.tzset()
            self.card(get)
        end = max(q["created"].split("..")[1] for p, q in get.calls if "created" in q)
        off = datetime.now(timezone.utc) - datetime.fromisoformat(end.replace("Z", "+00:00"))
        self.assertLess(abs(off), timedelta(minutes=5))

    def test_none_merged_and_no_runs_are_said(self):
        out = self.card(GitHub({}, {}))
        self.assertIn("none merged (7 days before: none merged)", out["PR lead time"])
        self.assertIn("no finished runs on pull requests (7 days before: no finished runs on pull requests)",
                      out["Gate pass rate"])  # Actions may still run on pushes

    def test_one_failed_read_leaves_the_other_values(self):
        out = self.card(GitHub({"pulls": pulls(2, 1, 5), "failure": OSError("x" * 300)},
                               {"pulls": OSError("Server Error (HTTP 502)"), "success": 1}))
        self.assertIn("2 (7 days before: unknown (Server Error (HTTP 502)))", out["PRs landed"])
        self.assertIn("5m00s median, opened to merged (7 days before: unknown (Server Error", out["PR lead time"])
        self.assertIn(f"unknown ({'x' * 100})   [source", out["Gate pass rate"])

    def test_limits_and_bad_replies_are_unknown(self):
        out = self.card(GitHub({"success": 1000}, {"success": 999}))
        self.assertIn("unknown (1,000 runs or more)", out["Gate pass rate"])
        out = self.card(GitHub({"incomplete": True}, {}))
        self.assertIn("unknown (GitHub search is incomplete)", out["PR lead time"])
        out = self.card(GitHub({"total": 1001, "pulls": pulls(100, 1, 1)}, {"total": 5}))  # 5 claimed, no items
        self.assertIn("unknown (more than 1,000 results)", out["PR lead time"])
        self.merge()
        out = self.card(GitHub({}, {"total": 5}))
        self.assertIn("0 (7 days before: unknown (GitHub search is incomplete))", out["PRs landed"])
        for reply in ("{}", "[]", "null", "", "<html>"):  # the last two are not JSON
            out = self.card(lambda path, params=None: json.loads(reply))
            self.assertIn("unknown (unexpected reply)", out["PR lead time"], reply)
            self.assertIn("unknown (unexpected reply)", out["Gate pass rate"], reply)

    def test_more_than_100_pull_requests(self):
        out = self.card(GitHub({"pulls": pulls(201, 1, 1)}, {}))
        self.assertIn("201 (7 days before: 0)", out["PRs landed"])

    def test_github_unreadable_falls_back_to_git_without_a_comparison(self):
        down = OSError("gh is not installed")
        get = GitHub({"pulls": down, "success": down}, {"pulls": pulls(3, 200, 1)})
        self.merge("Add a thing (#6)")
        out = self.card(get)
        self.assertEqual(out["PRs landed"], "PRs landed:         unknown (gh is not installed)   "
                         "[source: git, merge commits only]")  # git count 0: a squash merge leaves no merge commit
        self.assertIn("unknown (gh is not installed)   [source", out["PR lead time"])
        self.assertIn("at least 1 merge commit in git", out["Tokens per PR"])
        self.merge()
        self.assertEqual(self.card(get)["PRs landed"], "PRs landed:         at least 1   [source: git, merge commits only]")

    def test_tokens_per_pr_names_the_count_it_divides_by(self):
        self.merge()
        total = int(wr.session_tokens(str(SESSION), 3650))
        out = self.card(GitHub({"pulls": pulls(14, 1, 1)}, {}), days=3650, session=str(SESSION))
        self.assertIn("PRs landed:         14 ", out["PRs landed"])
        self.assertIn(f"Tokens per PR:      {total:,} (merge commits in git: 1); ", out["Tokens per PR"])

    def test_no_remote_calls_nothing(self):
        git(self.d, "remote", "remove", "origin")
        get = GitHub({}, {})
        out = self.card(get)
        for label in ("PRs landed", "PR lead time", "Gate pass rate"):
            self.assertIn("unknown (no github.com remote)", out[label])
        self.assertEqual(get.calls, [])

    def test_each_read_of_the_card_has_a_20_s_limit(self):
        with mock.patch.object(wr.hub, "gh_get", side_effect=OSError("no answer in 20 s")) as get:
            out = self.card(None)
        self.assertEqual({c[0][2] for c in get.call_args_list}, {20})
        self.assertIn("unknown (no answer in 20 s)", out["Gate pass rate"])

    def test_the_command_reads_through_gh(self):
        gh = self.d / "bin/gh"  # a stand-in: nothing here reaches the network
        gh.parent.mkdir()
        gh.write_text("#!/bin/sh\necho '{\"total_count\": 0, \"incomplete_results\": false, \"items\": []}'\n")
        gh.chmod(0o755)
        env = {**os.environ, "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}"}
        out = subprocess.run([sys.executable, str(RECEIPT), "--repo", str(self.d)], capture_output=True, text=True,
                             env=env).stdout
        self.assertIn("PRs landed:         0 (7 days before: 0)   [source: GitHub, acme/widgets", out)

    def test_without_the_delivery_skill_or_with_an_older_one(self):
        for name in ("weekly_receipt.py", "token_report.py"):
            to = self.d / "skills/agentic-ceo/scripts"
            to.mkdir(parents=True, exist_ok=True)
            shutil.copy(RECEIPT.parent / name, to / name)
        old = self.d / "skills/agentic-delivery/scripts/pipeline_hub.py"
        for present in (False, True):  # `install.sh --with-ceo` alone updates the card and leaves the other skill as it was
            if present:
                old.parent.mkdir(parents=True)
                old.write_text("# a release without window_stats\n")
            out = subprocess.run([sys.executable, str(to / "weekly_receipt.py"), "--repo", str(self.d)],
                                 capture_output=True, text=True).stdout
            self.assertEqual(out.count("unknown (agentic-delivery is missing or older than this card)"), 3, out)


class Receipt(unittest.TestCase):
    def test_nonpositive_days_rejected(self):
        for n in ("0", "-3"):
            self.assertEqual(subprocess.run([sys.executable, str(RECEIPT), "--days", n], capture_output=True).returncode, 2)

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_all_unknown_without_inputs(self):
        git(self.d, "init", "-q")  # empty repo: git log fails -> unknown, not 0
        out = receipt("--repo", str(self.d))
        for label in ("PRs landed:", "PR lead time:", "Gate pass rate:", "Review findings:", "Tokens per PR:", "Spend:", "Heavy-job holds:"):
            line = next(ln for ln in out.splitlines() if ln.startswith(label))
            self.assertIn("unknown", line)
            self.assertIn("[source:", line)

    def test_counts_prs_findings_holds_spend_tokens(self):
        git(self.d, "init", "-q")
        for s in ("Merge pull request #1 from acme/a", "Merge pull request #2 from acme/b", "plain commit"):
            git(self.d, "commit", "-q", "--allow-empty", "-m", s)
        (self.d / "f.txt").write_text("one\n\ntwo\nthree\n")
        (self.d / "h.txt").write_text("hold\n")
        (self.d / "s.csv").write_text("api_key_name,cost_usd\nENG-1-jane,1.50\nENG-2-bob,2.00\nENG-2-bob,n/a\n")
        rep = json.loads(subprocess.run([sys.executable, str(TOKEN), "--session", str(SESSION), "--json"],
                                        capture_output=True, text=True).stdout)
        total = int(rep["main"]["input_equivalent"] + rep["main"]["output_tokens"]
                    + rep["subagents_totals"]["input_equivalent"] + rep["subagents_totals"]["output_tokens"])
        out = receipt("--repo", str(self.d), "--findings", str(self.d / "f.txt"), "--holds", str(self.d / "h.txt"),
                      "--spend", str(self.d / "s.csv"), "--session", str(SESSION), "--days", "3650",
                      "--baseline", str(total))
        self.assertIn("PRs landed:         at least 2 ", out)
        self.assertIn("Review findings:    3 ", out)
        self.assertIn("Heavy-job holds:    1 ", out)
        self.assertIn("$3.50 (1 unpriced rows excluded)", out)
        self.assertIn(f"{total // 2:,}", out)
        self.assertIn("ESTIMATE", out)

    def test_no_baseline_is_unknown_not_guessed(self):
        git(self.d, "init", "-q")
        git(self.d, "commit", "-q", "--allow-empty", "-m", "Merge pull request #7 from acme/a")
        out = receipt("--repo", str(self.d), "--session", str(SESSION), "--days", "3650")
        self.assertIn("unknown (needs session tokens", out)


if __name__ == "__main__":
    unittest.main()
