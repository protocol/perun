#!/usr/bin/env python3
"""Tests for pr_asks.py: fixture GraphQL JSON and verdict text, subprocess mocked, no network."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"))
import pr_asks  # noqa: E402

NO = {"hasPreviousPage": False, "hasNextPage": False}


def cm(i, login, assoc, body="please add two assertions", typ="User"):
    a = None if login is None else {"login": login, "__typename": typ}
    return {"id": i, "author": a, "authorAssociation": assoc, "body": body, "createdAt": "2026-01-01T00:00:00Z"}


def conn(nodes, **pi):
    return {"pageInfo": {**NO, **pi}, "nodes": nodes}


def thread(i, resolved, *cs, **pi):
    return {"id": i, "isResolved": resolved, "comments": conn(list(cs), **pi)}


def pr(comments=(), reviews=(), threads=(), author="dev", **pi):
    return {"author": {"login": author}, "comments": conn(list(comments), **pi), "reviews": conn(list(reviews)),
            "reviewThreads": conn(list(threads))}


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = pr_asks.main(argv)
    return rc, out.getvalue(), err.getvalue()


def gh(stdout="", rc=0, stderr=""):
    return mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], rc, stdout, stderr))


class T(unittest.TestCase):
    def test_filter_trust_bots(self):
        p = pr([cm("C1", "boss", "MEMBER"), cm("C2", "dev", "OWNER"), cm("C3", "ci", "MEMBER", typ="Bot"),
                cm("C5", "rando", "NONE", "x" * 2000), cm("C6", None, "NONE")],
               threads=[thread("T2", True, cm("t2", "rev", "OWNER"))])
        asks = pr_asks.asks_from(p)
        self.assertEqual([a["id"] for a in asks], ["C1", "C3", "C5", "C6"])  # author + resolved dropped
        self.assertEqual([a["ref"] for a in asks], ["A1", "A2", "A3", "A4"])
        self.assertEqual([a["trusted"] for a in asks], [True, False, False, False])  # bot listed, untrusted
        self.assertTrue(asks[1]["bot"])
        self.assertEqual(len(asks[2]["text"]), pr_asks.MAX_TEXT)

    def test_review_body_and_thread_replies(self):
        p = pr(reviews=[cm("R1", "boss", "OWNER", "fix x"), cm("R2", "boss", "OWNER", "  ")],
               threads=[thread("T1", False, cm("t1", "rev", "MEMBER"), cm("t1b", "dev", "OWNER"),
                               cm("t1c", "rev", "MEMBER", "later reply"))])
        self.assertEqual([a["id"] for a in pr_asks.asks_from(p)], ["R1", "t1", "t1c"])

    def test_truncated(self):
        for p in (pr(hasPreviousPage=True), pr(threads=[thread("T", False, cm("t", "r", "OWNER"), hasNextPage=True)])):
            with self.assertRaises(pr_asks.Truncated):
                pr_asks.asks_from(p)

    def test_missing_anchored(self):
        asks = [{"ref": f"A{i}", "trusted": True} for i in (1, 10)] + [{"ref": "A2", "trusted": False}]
        self.assertEqual(pr_asks.missing(asks, "A10: addressed in abc"), ["A1"])  # A1 is not A10
        self.assertEqual(pr_asks.missing(asks, "A1: not addressed\nA10: open-blockingish"), ["A1", "A10"])
        self.assertEqual(pr_asks.missing(asks, "not A1: addressed\nA10 addressed"), ["A1", "A10"])  # anchored, colon
        self.assertEqual(pr_asks.missing(asks, "- A1: out-of-scope r\n* A10: open-nonblocking r"), [])
        self.assertEqual(pr_asks.missing([{"ref": "A1", "trusted": False}], ""), [])  # no trusted asks: pass

    def test_fetch_mocked(self):
        ok = json.dumps({"data": {"repository": {"pullRequest": pr([cm("C1", "boss", "MEMBER")])}}})
        with gh(ok) as m:
            rc, out, _ = run(["fetch", "--repo", "o/n", "--pr", "7"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)[0]["ref"], "A1")
        self.assertIn("p=7", m.call_args[0][0])
        trunc = json.dumps({"data": {"repository": {"pullRequest": pr(hasPreviousPage=True)}}})
        with gh(trunc):
            rc, out, err = run(["fetch", "--repo", "o/n", "--pr", "7"])
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("more than one page", err)

    def test_fetch_errors_no_traceback(self):
        bad = ['{"data":{"repository":{"pullRequest":null}}}', '{"data":null}', "not json",
               '{"errors":[{"message":"boom"}],"data":{"repository":{"pullRequest":null}}}']
        for s in bad:
            with gh(s), self.assertRaises(SystemExit) as e:
                run(["fetch", "--repo", "o/n", "--pr", "7"])
            self.assertIn("pr_asks:", str(e.exception))
        with gh("", 1, "no auth"), self.assertRaises(SystemExit) as e:
            run(["fetch", "--repo", "o/n", "--pr", "7"])
        self.assertIn("no auth", str(e.exception))

    def test_check_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            a, v = os.path.join(d, "a.json"), os.path.join(d, "v.txt")
            Path(a).write_text(json.dumps(pr_asks.asks_from(pr([cm("C1", "boss", "MEMBER")]))))
            Path(v).write_text("A1: addressed\n")
            self.assertEqual(run(["check", "--asks", a, "--verdict", v])[0], 0)
            Path(v).write_text("A1 addressed\n")
            self.assertEqual(run(["check", "--asks", a, "--verdict", v])[0], 1)
            rc, _, err = run(["check", "--asks", os.path.join(d, "nope"), "--verdict", v])
            self.assertEqual(rc, 1)
            self.assertIn("cannot read", err)
            Path(a).write_text("{bad")
            self.assertEqual(run(["check", "--asks", a, "--verdict", v])[0], 1)


if __name__ == "__main__":
    unittest.main()
