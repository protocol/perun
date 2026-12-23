#!/usr/bin/env python3
"""Lane safety pins: lane_guard labels an own-process-tree-only occupancy scan, and destructive_guard warns on a write
target built from a variable that a fresh shell would not have. Offline; commands are only classified, never run."""
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SK = ROOT / ".claude/skills/agentic-delivery/scripts"
sys.path.insert(0, str(SK))
import lane_guard  # noqa: E402
import lane_liveness as ll  # noqa: E402

GUARD = SK / "destructive_guard.py"


def guard(cmd, env=None):
    e = {k: v for k, v in os.environ.items() if k not in ("OUT", "SAFEVAR")}
    e.update(env or {})
    r = subprocess.run([sys.executable, "-I", str(GUARD)], input=cmd, capture_output=True, text=True, env=e)
    return r.returncode, r.stdout


class OwnTree(unittest.TestCase):
    def scan(self, extra):
        out = f"p{os.getpid()}\\nn/\\np{os.getppid()}\\nn/\\n{extra}".replace("\\n", "\n")
        proc = mock.Mock(returncode=0, stdout=out)
        with mock.patch.object(ll.subprocess, "run", return_value=proc):
            return ll._cwd_pids_via_lsof("/nonexistent-root")[1]

    def test_only_own_tree_is_noted(self):
        self.assertEqual(self.scan(""), ll.OWN_TREE_ONLY)

    def test_a_live_foreign_pid_clears_the_note(self):
        self.assertIsNone(self.scan("p1\nn/\n"))

    def test_guard_labels_ok(self):
        git = {"--show-toplevel": "/w", "--git-dir": "/w/.git/worktrees/x", "--git-common-dir": "/m/.git", "--short": "lane/x"}
        with mock.patch.object(lane_guard, "_git", side_effect=lambda a, c, g: (0, git[a[-1] if a[-1] != "HEAD" else "--short"])), \
                mock.patch.object(lane_guard, "_default_branches", return_value=({"main"}, None)):
            code, msg = lane_guard.check("/w", expect_branch="lane/x",
                                         occupancy_scanner=lambda r: (set(), "lsof ok (occupancy scope: own process tree only)"))
            self.assertIn("LANE_GUARD OK (occupancy scope: own process tree only)", msg)
            code, msg = lane_guard.check("/w", expect_branch="lane/x", occupancy_scanner=lambda r: (set(), "lsof ok"))
        self.assertTrue(msg.startswith("LANE_GUARD OK:"), msg)


def warned(cmd, env=None):
    rc, out = guard(cmd, env)
    assert rc == 0, (cmd, rc)
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""


class UnsetWriteVar(unittest.TestCase):
    def test_redirect_to_unset_var_warns_and_allows(self):
        rc, out = guard('echo hi > "$OUT/a.txt"')
        self.assertEqual(rc, 0)
        j = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(j["hookEventName"], "PreToolUse")
        self.assertIn("$OUT", j["additionalContext"])

    def test_target_forms_warn(self):
        for c in ('echo x | tee $OUT/f', 'mkdir -p ${OUT}/d', 'cp a.txt $OUT/', 'mv a $OUT/b', 'cmd 2>$OUT/x',
                  'cmd &>$OUT/x', 'cmd > "$OUT"/x', 'cp a b "$OUT"/c', 'mkdir -p a $OUT/b', 'tee a $OUT/b'):
            self.assertIn("$OUT", warned(c), c)

    def test_cp_mv_source_is_not_a_target(self):
        for c in ('cp $OUT/a b', 'mv $OUT/a /tmp/b', 'cp -r $OUT/a b'):
            self.assertEqual(warned(c), "", c)

    def test_heredoc_body_is_data(self):
        self.assertEqual(warned("cat > f <<'EOF'\necho x > $OUT/a\nEOF"), "")
        self.assertIn("$OUT", warned("bash <<'EOF'\necho x > $OUT/a\nEOF"))

    def test_loop_read_select_count_as_assignment(self):
        for c in ('for OUT in a b; do echo > $OUT/x; done', 'read -r OUT; echo > $OUT/x', 'read -r A OUT; echo > $OUT/x',
                  'select OUT in a b; do echo > $OUT/x; done'):
            self.assertEqual(warned(c), "", c)
        self.assertIn("$OUT", warned('for X in a; do echo > $OUT/x; done'))

    def test_positional_digits_skipped(self):
        self.assertEqual(warned('echo hi > $1/a'), "")

    def test_assigned_env_set_or_guarded_pass(self):
        for c, env in (('OUT=/tmp/x; echo hi > "$OUT/a"', None), ('echo hi > ${OUT:?}/a', None),
                       ('echo hi > "$HOME/a"', None), ('echo hi > $SAFEVAR/a', {"SAFEVAR": "/tmp"}),
                       ('echo hi > ${OUT:-/tmp}/a', None), ('echo hi', None)):
            self.assertEqual(guard(c, env), (0, ""), c)

    def test_check_error_adds_no_warning(self):
        sys.path.insert(0, str(SK))
        import destructive_guard_core as core
        with mock.patch.object(core, "_unset_write_vars", side_effect=RuntimeError), \
                mock.patch.object(sys, "stdin", io.StringIO('echo > $OUT/a')), mock.patch("sys.stdout", io.StringIO()) as o:
            self.assertEqual(core._run(), 0)
        self.assertEqual(o.getvalue(), "")


class Chain(unittest.TestCase):
    def test_lsof_to_guard_label(self):
        out = f"p{os.getpid()}\nn/\n"
        git = {"--show-toplevel": "/w", "--git-dir": "/w/.git/worktrees/x", "--git-common-dir": "/m/.git", "--short": "lane/x"}
        with mock.patch.object(shutil, "which", return_value="/usr/bin/lsof"), \
                mock.patch.object(ll.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=out)), \
                mock.patch.object(lane_guard, "_git", side_effect=lambda a, c, g: (0, git[a[-1] if a[-1] != "HEAD" else "--short"])), \
                mock.patch.object(lane_guard, "_default_branches", return_value=({"main"}, None)):
            pids, detail = ll.cwd_pids("/nonexistent-root")
            self.assertEqual(pids, set())
            self.assertIn(ll.OWN_TREE_ONLY, detail)
            _, msg = lane_guard.check("/w", expect_branch="lane/x", occupancy_scanner=lambda r: (set(), detail))
        self.assertIn("LANE_GUARD OK (occupancy scope: own process tree only)", msg)

    def test_descendant_is_excluded(self):
        kid = 999991
        out = f"p{os.getpid()}\nn/\np{kid}\nn/\n"
        ps = f"{kid} {os.getpid()}\n"
        def run(cmd, **k):
            return mock.Mock(returncode=0, stdout=ps if cmd[0] == "ps" else out)
        with mock.patch.object(ll.subprocess, "run", side_effect=run), mock.patch.object(ll, "_pid_alive", return_value=True), \
                mock.patch.object(ll, "process_ancestors", return_value={os.getpid()}):
            self.assertEqual(ll._cwd_pids_via_lsof("/nonexistent-root")[1], ll.OWN_TREE_ONLY)
            run2 = lambda cmd, **k: mock.Mock(returncode=0, stdout="" if cmd[0] == "ps" else out)
        with mock.patch.object(ll.subprocess, "run", side_effect=run2), mock.patch.object(ll, "_pid_alive", return_value=True), \
                mock.patch.object(ll, "process_ancestors", return_value={os.getpid()}):
            self.assertIsNone(ll._cwd_pids_via_lsof("/nonexistent-root")[1])


class Preamble(unittest.TestCase):
    def test_pinned_lines(self):
        t = (ROOT / ".claude/skills/agentic-delivery/templates/lane-preamble.md").read_text()
        self.assertIn("Fix lanes: step 1 is read-only", t)
        self.assertIn("or goes beyond the brief's scope", t)
        self.assertIn("Every tool call is a fresh shell", t)


if __name__ == "__main__":
    unittest.main()
