#!/usr/bin/env python3
"""Host-shaped SubagentStop payloads: Claude Code sends the parent session's cwd for a lane that `cd`s into its
lane_worktree.sh tree. handback_cap.check() must check and reap only a tree it can prove is the lane's own.
Throwaway repos under a temp dir only; no network."""
import contextlib, io, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / ".claude/skills/agentic-delivery/scripts"))
sys.path.insert(0, str(HERE))
import handback_cap as hc  # noqa: E402
from test_lane_worktree_reap import Base, git  # noqa: E402


class HostCwd(Base):
    def stop(self, cwd, agent="L1"):
        """check() with the process scans stubbed (nothing running); returns (rc, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as st, mock.patch.object(hc, "STATE_DIR", st), \
                mock.patch.dict(os.environ, {"PERUN_BACKGROUND_GUARD": "warn", "HANDBACK_AUDIT_LEDGER": "off"}), \
                mock.patch.object(hc, "_push_running", lambda c: False), mock.patch.object(hc, "_bg_running", lambda c: []), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = hc.check({"agent_id": agent, "cwd": cwd, "last_assistant_message": "status=VERIFIED"})
        return rc, out.getvalue(), err.getvalue()

    def session(self, linked):
        if not linked:
            return self.repo
        s = self.t + "/session"
        git(self.repo, "worktree", "add", "-q", "-b", "sess", s, "origin/main")
        return s

    def test_session_cwd_is_never_checked_lane_tree_elsewhere(self):
        for linked in (True, False):
            with self.subTest(linked=linked):
                s = self.session(linked)
                Path(s, f"stray{linked}.txt").write_text("x")  # the session's own untracked file
                lane = self.mk(f"a{linked}", agent="L1")
                Path(lane, "mine.txt").write_text("x")  # the lane's dirty tree: not reportable without a cwd that names it
                rc, out, err = self.stop(s)
                self.assertEqual(rc, 0); self.assertEqual(out, "")  # no dirty note about the session's tree
                self.assertEqual(err.count("COULD_NOT_CHECK"), 1); self.assertEqual(err.count("\n"), 1)
                self.assertTrue(os.path.isdir(lane))

    def test_lane_made_tree_named_by_marker_is_checked_and_reaped(self):
        lane = self.mk("a", agent="L1"); Path(lane, "x.txt").write_text("x")
        rc, out, err = self.stop(lane)
        self.assertIn("dirty worktree", out); self.assertNotIn("COULD_NOT_CHECK", err); self.assertTrue(os.path.isdir(lane))
        os.remove(lane + "/x.txt")
        self.assertEqual(self.stop(lane)[0], 0); self.assertFalse(os.path.exists(lane))

    def test_orchestrator_made_or_sibling_tree_is_not_provable(self):
        for name, mark in (("orch", ""), ("sib", "L2")):
            lane = self.mk(name, agent=mark); Path(lane, "x.txt").write_text("x")
            rc, out, err = self.stop(lane)
            self.assertEqual((rc, out), (0, "")); self.assertEqual(err.count("COULD_NOT_CHECK"), 1)
            os.remove(lane + "/x.txt"); self.stop(lane)
            self.assertTrue(os.path.isdir(lane), name)  # never reaped

    def test_host_isolated_worktree_named_by_agent_id_is_checked(self):
        wt = self.repo + "/.claude/worktrees/agent-abc123"
        git(self.repo, "worktree", "add", "-q", "-b", "iso", wt, "origin/main"); Path(wt, "x.txt").write_text("x")
        self.assertIn("dirty worktree", self.stop(wt, agent="abc123")[1])
        other = self.repo + "/.claude/worktrees/agent-zzz999"
        git(self.repo, "worktree", "add", "-q", "-b", "iso2", other, "origin/main"); Path(other, "x.txt").write_text("x")
        self.assertEqual(self.stop(other, agent="abc123")[1], "")  # another agent's worktree

    def test_unproven_shapes(self):
        d = self.t + "/proj-abc123"; os.makedirs(d)
        anc = d + "/wt"; git(self.repo, "worktree", "add", "-q", "-b", "anc", anc, "origin/main")
        oth = self.repo + "/.claude/worktrees/agent-xabc1234"; git(self.repo, "worktree", "add", "-q", "-b", "oth", oth, "origin/main")
        for cwd, agent in ((anc, "abc123"), (oth, "abc123"), (anc, ""), (oth, "")):
            self.assertIsNone(hc._own_cwd({"agent_id": agent, "cwd": cwd}), (cwd, agent))
        self.assertEqual(self.stop(anc, agent="abc123")[2].count("COULD_NOT_CHECK"), 1)
        self.assertEqual(self.stop(anc, agent="")[0], 0)

    def test_readonly_and_missing_cwd_print_nothing(self):
        for cwd, typ in ((self.repo, "security-reviewer"), ("", None), (None, None)):
            err = io.StringIO()
            with tempfile.TemporaryDirectory() as st, mock.patch.object(hc, "STATE_DIR", st), mock.patch.dict(os.environ, {"HANDBACK_AUDIT_LEDGER": "off"}), \
                    contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                rc = hc.check({"agent_id": "L1", "agent_type": typ, "cwd": cwd, "last_assistant_message": "status=VERIFIED"})
            self.assertEqual(rc, 0); self.assertNotIn("COULD_NOT_CHECK", err.getvalue())


if __name__ == "__main__":
    unittest.main()
