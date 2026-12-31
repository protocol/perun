"""share_learning.py records `created` only for a confirmed issue address and files nothing on an unreadable search.

`gh` is a fake script named by $GH: it logs each call and prints what the case asks. Each run is a separate
process with its own policy, banlist, ledger and rate file in a temporary directory. No real `gh`, no network.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/contribution/scripts/share_learning.py"
REPO = "protocol/perun"
URL = f"https://github.com/{REPO}/issues/7"
TITLE = "Confirm a new issue"
FAKE = """#!/bin/sh
echo "$2" >> "$FAKE_LOG"
sleep "${FAKE_SLEEP:-0}"
if [ "$2" = list ]; then printf %s "$FAKE_LIST"; else printf %s "$FAKE_CREATE"; fi
"""


class Confirm(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = self.d = Path(tmp.name)
        (d / "gh").write_text(FAKE)
        (d / "gh").chmod(0o755)
        (d / "policy.json").write_text('{"share_learnings": "auto"}')
        for name in (".banlist.txt", ".banlist.local.txt"):
            (d / name).write_text("Acme Capital\n")
        self.env = {**os.environ, "GH": str(d / "gh"), "FAKE_LOG": str(d / "calls"), "BANLIST_DIR": str(d),
                    "PERUN_POLICY": str(d / "policy.json"), "PERUN_LEDGER": str(d / "ledger"),
                    "PERUN_RATE_FILE": str(d / "rate"), "PERUN_UPSTREAM": REPO, "GH_HOST": ""}

    def start(self, listing="[]", create=URL + "\n", title=TITLE, args=(), **env):
        return subprocess.Popen(
            [sys.executable, str(SCRIPT), "--text", "An invented lesson.", "--title", title, "--send", *args],
            env={**self.env, "FAKE_LIST": listing, "FAKE_CREATE": create, **env}, cwd=self.d,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def run_share(self, **kw):
        p = self.start(**kw)
        p.communicate(timeout=60)
        return p.returncode

    def calls(self):
        f = self.d / "calls"
        return f.read_text().split() if f.is_file() else []

    def ledger(self):
        f = self.d / "ledger"
        return [(e["status"], e["url"]) for e in map(json.loads, f.read_text().splitlines())] if f.is_file() else []

    def rated(self):
        f = self.d / "rate"
        return len(f.read_text().split()) if f.is_file() else 0

    def reset(self):
        for name in ("calls", "ledger", "rate"):
            (self.d / name).unlink(missing_ok=True)

    def test_incomplete_search_answer_files_nothing(self):
        ok = {"number": 1, "title": "x", "state": "OPEN"}
        bad = ["", "{}", '""', "null", "not json", json.dumps([{"title": TITLE, "state": "OPEN"}]),
               '[{"title":null}]', json.dumps([ok, {**ok, "number": True}]), json.dumps([{**ok, "number": 0}]),
               json.dumps([{**ok, "state": "?"}])]
        for listing in bad:
            with self.subTest(listing=listing):
                self.reset()
                self.assertEqual(self.run_share(listing=listing), 2)
                self.assertEqual(self.calls(), ["list"])
                self.assertEqual(self.ledger(), [])

    def test_create_without_one_issue_address_is_unconfirmed_and_not_retried(self):
        bad = ["", "  \n", "success", "https://github.com/acme/other/issues/7",
               f"https://github.com/{REPO}/pull/7", f"{URL}\ndone", f"done\n{URL}", f"{URL}\n{URL}",
               f"https://example.com/{REPO}/issues/7", f"https://github.com/{REPO}/issues/0"]
        for create in bad:
            with self.subTest(create=create):
                self.reset()
                self.assertEqual(self.run_share(create=create), 2)
                self.assertEqual(self.ledger(), [("unconfirmed", "")])
                self.assertEqual(self.rated(), 1)
                self.assertEqual(self.run_share(), 2)
                self.assertEqual(self.calls(), ["list", "create"])

    def test_valid_answer_and_duplicates(self):
        self.assertEqual(self.run_share(create=f"  {URL}\n"), 0)
        self.assertEqual(self.ledger(), [("created", URL)])
        for state in ("OPEN", "CLOSED"):
            with self.subTest(state=state):
                self.reset()
                self.assertEqual(self.run_share(listing=json.dumps([{"number": 3, "title": TITLE, "state": state}])), 0)
                self.assertEqual(self.ledger(), [("duplicate", "3")])
                self.assertEqual(self.calls(), ["list"])

    def test_expected_host_is_the_one_gh_uses(self):
        ghe, public = (f"https://{h}/acme/tools/issues/7" for h in ("ghe.example.com", "github.com"))
        for repo, host, create, want in (("acme/tools", "ghe.example.com", ghe, "created"),
                                         ("ghe.example.com/acme/tools", "", ghe, "created"),
                                         ("acme/tools", "ghe.example.com", public, "unconfirmed"),
                                         ("ghe.example.com/acme/tools", "", public, "unconfirmed"),
                                         ("acme/tools", "", ghe, "unconfirmed")):
            with self.subTest(repo=repo, host=host, create=create):
                self.reset()
                self.run_share(create=create, args=("--repo", repo, "--allow-repo", repo), GH_HOST=host)
                self.assertEqual([status for status, _ in self.ledger()], [want])

    def test_an_address_on_another_host_is_shown_with_the_way_out(self):
        p = self.start(create="https://ghe.example.com/acme/tools/issues/7\n", args=("--repo", "acme/tools", "--allow-repo", "acme/tools"))
        err = p.communicate(timeout=60)[1]
        self.assertEqual(p.returncode, 2)
        self.assertIn("https://ghe.example.com/acme/tools/issues/7", err)
        self.assertIn("GH_HOST", err)

    def test_broken_ledger_lines_do_not_stop_a_filing(self):
        (self.d / "ledger").write_bytes(b'\xff\nnot json\n[]\n{"status": "unconfirmed"}\n')
        self.assertEqual(self.run_share(), 0)
        self.assertEqual(self.calls(), ["list", "create"])

    def test_two_runs_at_once_keep_the_daily_limit(self):
        (self.d / "rate").write_text(f"{int(time.time())}\n" * 2)
        runs = [self.start(title=t, FAKE_SLEEP="1") for t in (TITLE, "Another unrelated lesson")]
        for p in runs:
            p.communicate(timeout=60)
        self.assertEqual(sorted(p.returncode for p in runs), [0, 2])
        self.assertEqual(self.calls().count("create"), 1)
        self.assertEqual(self.rated(), 3)


if __name__ == "__main__":
    unittest.main()
