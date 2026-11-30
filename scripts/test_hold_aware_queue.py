#!/usr/bin/env python3
"""Tests for hold-aware queues: flow_alarm's stop-starting count skips held and off-base PRs (#2226); the merge train and the preflight
park or refuse a branch that carries a held PR's work, including a merge of an older head (#2546). Offline: temp repos, a fake gh."""
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from types import SimpleNamespace

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / ".claude/skills/agentic-delivery/scripts"
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(SCRIPTS)]
import flow_alarm as fl  # noqa: E402
import landing_watchdog as lw  # noqa: E402
import merge_train as mt  # noqa: E402
import preflight as pf  # noqa: E402
import test_flow_alarm as fa  # noqa: E402

HOLD = [{"name": "Do-Not-Merge"}]  # the policy default, any case


def pr(n, base="main", labels=()):
    return {**fa.GREEN, "number": n, "baseRefName": base, "labels": list(labels)}


class FlowCount(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="hold-queue-")
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        fa.git(self.repo, "init", "-q", "-b", "main")
        fa.git(self.repo, "commit", "-q", "--allow-empty", "-m", "base")
        fa.git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        fa.git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

    def hook(self, prs):
        stdin = json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr create --title x"}, "cwd": self.repo})
        return fa.run([], prs, stdin=stdin, cwd=self.repo)

    def test_held_and_release_prs_are_not_queue(self):
        held = [pr(n, labels=HOLD) for n in (1, 2, 3, 4)]
        self.assertEqual(self.hook(held + [pr(5, base="production")]).returncode, 0)  # 4 held + 1 release + 0 real

    def test_deny_lists_queue_and_parked(self):
        r = self.hook([pr(1, labels=HOLD), pr(2, base="production")] + [pr(n) for n in range(10, 15)])
        self.assertEqual(r.returncode, 2)
        self.assertIn("5 ready-but-unmerged", r.stderr)
        self.assertIn("Counted queue #10 #11 #12 #13 #14; parked (not counted) #1 #2.", r.stderr)

    def test_four_real_members_still_pass_under_the_cap(self):
        self.assertEqual(self.hook([pr(1, labels=HOLD)] + [pr(n) for n in range(10, 14)]).returncode, 0)


class Landing(FlowCount):
    """`_landing`: env, then policy, then origin/HEAD, then None (parked-by-base is not judged)."""

    def land(self, cwd=None, env=None, policy=""):
        with mock.patch.dict(os.environ, env or {}), mock.patch.object(lw, "_policy_branch", return_value=policy):
            os.environ.pop("PERUN_LANDING_BRANCH", None) if not env else None
            return fl._landing(cwd or self.repo)

    def test_fallback_order(self):
        self.assertEqual(self.land(env={"PERUN_LANDING_BRANCH": "dev"}, policy="pol"), "dev")
        self.assertEqual(self.land(policy="pol"), "pol")
        self.assertEqual(self.land(), "main")  # origin/HEAD
        self.assertIsNone(self.land(cwd=tempfile.mkdtemp(prefix="no-repo-")))  # no repo, nothing set


class Fixture(unittest.TestCase):
    """origin with main and held PR A (refs/pull/1: a1, a2); B (#2) merged A's head; C (#3) merged A's OLDER head a1; D (#4) unrelated."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hold-carry-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = dict(fa.ENV)
        self.origin, self.work = f"{self.tmp}/origin.git", f"{self.tmp}/work"
        self.g(self.tmp, "init", "-q", "--bare", "-b", "main", self.origin)
        self.g(self.tmp, "clone", "-q", self.origin, self.work)
        self.write("base.txt", "base\n")
        self.g(self.work, "add", "-A")
        self.g(self.work, "commit", "-qm", "base")
        self.g(self.work, "push", "-q", "origin", "HEAD:main")
        self.base = self.rev("HEAD")
        self.g(self.work, "checkout", "-qb", "a")
        self.commit("a.txt", "a1\n")
        self.a1 = self.rev("HEAD")
        self.commit("a.txt", "a1\na2\n")
        self.a2 = self.rev("HEAD")
        for name, head in (("b", self.a2), ("c", self.a1)):
            self.g(self.work, "checkout", "-qb", name, self.base)
            self.g(self.work, "merge", "-q", "--no-ff", "-m", "merge a", head)
            self.commit(f"{name}.txt", name + "\n")
        self.g(self.work, "checkout", "-qb", "d", self.base)
        self.commit("d.txt", "d\n")
        self.g(self.work, "checkout", "-q", "main")
        self.heads = {n: self.rev(b) for n, b in ((1, "a"), (2, "b"), (3, "c"), (4, "d"))}
        for n, sha in self.heads.items():
            self.g(self.work, "push", "-q", "origin", f"{sha}:refs/pull/{n}/head")

    def g(self, cwd, *a):
        return subprocess.run(["git", *a], cwd=cwd, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def rev(self, ref):
        return self.g(self.work, "rev-parse", ref)

    def write(self, name, text):
        pathlib.Path(self.work, name).write_text(text)

    def commit(self, name, text):
        self.write(name, text)
        self.g(self.work, "add", "-A")
        self.g(self.work, "commit", "-qm", f"edit {name}")


class TrainScreen(Fixture):
    def train(self):
        def runner(argv, cwd=None, timeout=None):
            if argv[0] == "gh":
                return 0, "", ""
            p = subprocess.run(argv, cwd=cwd or self.work, env=self.env, capture_output=True, text=True)
            return p.returncode, p.stdout, p.stderr
        a = SimpleNamespace(repo=None, state=f"{self.tmp}/s.json", base="main", remote="origin", partial_dir=f"{self.tmp}/pp", allow_forks=False)
        t = mt.Train(a, runner, io.StringIO(), lambda s: None)
        t.base_sha = self.base
        return t

    def members(self):
        return [{"number": n, "head": self.heads[n]} for n in (2, 3, 4)]

    def test_carriers_are_skipped_naming_the_held_pr(self):
        t = self.train()
        t.held_prs = [{"number": 1}]
        kept = t.screen_held(self.members())
        self.assertEqual([m["number"] for m in kept], [4])  # B (merged a2) and C (merged older a1) both go; D passes
        out = t.out.getvalue()
        self.assertIn("SKIP #2 carries a cherry-pick of held PR #1; ways out: land #1 first", out)
        self.assertIn("SKIP #3 carries a cherry-pick of held PR #1", out)
        self.assertIn("rebuild the branch from main without its commits", out)
        # the older-head case: A's current head is not an ancestor of C, so an ancestor test alone would have missed it
        self.assertEqual(subprocess.run(["git", "merge-base", "--is-ancestor", self.a2, self.heads[3]], cwd=self.work).returncode, 1)

    def test_squashed_copy_is_caught_by_reverse_apply(self):
        self.g(self.work, "checkout", "-qb", "s", self.base)
        self.write("a.txt", "a1\na2\n")
        self.g(self.work, "add", "-A")
        self.g(self.work, "commit", "-qm", "squashed a")
        t = self.train()
        t.held_prs = [{"number": 1}]
        self.assertEqual(t.screen_held([{"number": 9, "head": self.rev("s")}]), [])
        self.assertIn("carries a copy of held PR #1", t.out.getvalue())

    def test_passes_once_the_held_pr_is_gone_or_the_branch_is_rebuilt(self):
        t = self.train()
        t.held_prs = []  # the held PR landed or its hold lifted: nothing to screen
        self.assertEqual(len(t.screen_held(self.members())), 3)
        self.g(self.work, "checkout", "-qb", "b2", self.base)
        self.commit("b.txt", "b\n")  # rebuilt from base without A
        t.held_prs = [{"number": 1}]
        self.assertEqual(len(t.screen_held([{"number": 2, "head": self.rev("b2")}])), 1)  # a file-free branch is not touched

    def test_a_file_overlap_alone_is_not_a_park(self):
        self.g(self.work, "checkout", "-qb", "o", self.base)
        self.commit("a.txt", "other\n")
        t = self.train()
        t.held_prs = [{"number": 1}]
        self.assertEqual(len(t.screen_held([{"number": 9, "head": self.rev("o")}])), 1)

    def test_eligible_lists_held_prs(self):
        t = self.train()
        prs = [{"number": 1, "headRefOid": self.heads[1], "isDraft": False, "mergeable": "MERGEABLE", "isCrossRepository": False,
                "labels": [{"name": "do-not-merge"}], "comments": []}]
        t.runner = lambda argv, cwd=None, timeout=None: (0, json.dumps(prs), "")
        t.eligible()
        self.assertEqual(t.held_prs, [{"number": 1}])


class PreflightRefusal(Fixture):
    def check(self, branch, labels=("do-not-merge",)):
        gh = pathlib.Path(self.tmp, "gh")
        prs = [{"number": 1, "headRefOid": self.heads[1], "headRefName": "a", "labels": [{"name": n} for n in labels]}]
        gh.write_text(f"#!/bin/sh\ncat <<'EOF'\n{json.dumps(prs)}\nEOF\n")
        gh.chmod(0o755)
        self.g(self.work, "checkout", "-q", branch)
        old = {k: os.environ.get(k) for k in ("PERUN_GH", *self.env)}
        os.environ.update(self.env, PERUN_GH=str(gh))
        cwd = os.getcwd()
        os.chdir(self.work)
        try:
            return pf.held_refusals("origin/main")
        finally:
            os.chdir(cwd)
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def test_b_and_c_are_refused_naming_a(self):
        self.g(self.work, "fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
        for br in ("b", "c"):
            r = self.check(br)
            self.assertEqual(len(r), 1, (br, r))
            self.assertIn("held PR #1; ways out: land #1 first once its hold lifts, or rebuild this branch from origin/main without its commits", r[0])

    def test_unrelated_branch_the_held_branch_itself_and_a_lifted_hold_pass(self):
        self.g(self.work, "fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
        self.assertEqual(self.check("d"), [])
        self.assertEqual(self.check("a"), [])  # the held PR is not refused for carrying itself
        self.assertEqual(self.check("b", labels=("ready",)), [])  # no longer held

    def test_unreadable_policy_fails_closed(self):
        bad = pathlib.Path(self.tmp, "policy.json")
        bad.write_text("{")
        with mock.patch.dict(os.environ, {"PERUN_POLICY": str(bad)}), self.assertRaises(RuntimeError):
            pf.held_refusals("origin/main")
        p = subprocess.run([sys.executable, str(SCRIPTS / "preflight.py"), "--check-held", "origin/main"], cwd=self.work,
                           env={**self.env, "PERUN_POLICY": str(bad)}, capture_output=True, text=True)
        self.assertEqual(p.returncode, 3, p)

    def test_cli_exit_codes(self):
        gh = pathlib.Path(self.tmp, "gh")
        gh.write_text("#!/bin/sh\nexit 1\n")
        gh.chmod(0o755)
        p = subprocess.run([sys.executable, str(SCRIPTS / "preflight.py"), "--check-held", "origin/main"], cwd=self.work,
                           env={**self.env, "PERUN_GH": str(gh)}, capture_output=True, text=True)
        self.assertEqual(p.returncode, 3, p)  # an unread hold state is never a pass


if __name__ == "__main__":
    unittest.main()
