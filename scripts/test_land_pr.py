#!/usr/bin/env python3
"""land_pr.py: offline; `gh` is a stub on PATH, git is real (bare origin in a temp dir)."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".claude/skills/agentic-delivery/scripts/land_pr.py"
NOREPLY = "42+jane-smith@users.noreply.github.com"
# Answers by endpoint; the PR head is the live tip of origin's `feat`, BEHIND while origin/main is not its ancestor.
STUB = """#!/bin/sh
echo "$*" >> "$FAKE/calls.log"
O="$FAKE/acme/widgets.git"
H=$(git --git-dir="$O" rev-parse refs/heads/feat)
if git --git-dir="$O" merge-base --is-ancestor refs/heads/main refs/heads/feat; then S=CLEAN; else S=BEHIND; fi
case "$*" in
  "api user") cat "$FAKE/user.json" 2>/dev/null || exit 1 ;;
  *"pr merge"*) [ -f "$FAKE/mergefail" ] && { echo boom >&2; exit 1; }; exit 0 ;;
  *graphql*) N=$(( $(cat "$FAKE/gcount" 2>/dev/null || echo 0) + 1 )); echo $N > "$FAKE/gcount"
     [ -f "$FAKE/stale" ] && [ "$N" = "$(cut -d: -f1 "$FAKE/stale")" ] && H=$(cut -d: -f2 "$FAKE/stale")
     printf '{"data":{"repository":{"pullRequest":{"state":"OPEN","isDraft":false,"headRefOid":"%s","baseRefName":"main","mergeable":"MERGEABLE","mergeStateStatus":"%s","reviewDecision":null,"labels":{"nodes":[]}}}}}' "$H" "$S"
     if [ -f "$FAKE/movehead" ]; then sh "$FAKE/movehead"; rm -f "$FAKE/movehead"; fi ;;
  *check-runs*) printf '{"total_count":1,"check_runs":[{"id":1,"name":"unit","status":"completed","conclusion":"success","head_sha":"%s","completed_at":"2026-01-01T00:00:00Z","app":{"id":1},"check_suite":{"id":1}}]}' "$H" ;;
  */status*) echo '{"statuses":[{"context":"perun/review","state":"success"}]}' ;;
  */pulls/7) R=acme/widgets; [ -f "$FAKE/fork" ] && R=evil/widgets; [ -f "$FAKE/oldsha" ] && H=$(cat "$FAKE/oldsha")
     printf '{"head":{"ref":"feat","sha":"%s","repo":{"full_name":"%s"}},"base":{"ref":"main"}}' "$H" "$R" ;;
  *) echo "unexpected gh call: $*" >&2; exit 1 ;;
esac
"""
GIT = ["git", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com"]


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        gh = self.d / "gh"
        gh.write_text(STUB)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        self.env = {**os.environ, "PATH": f"{self.d}{os.pathsep}{os.environ['PATH']}", "FAKE": str(self.d)}
        for var in ("GH_TOKEN", "GITHUB_TOKEN"):
            self.env.pop(var, None)
        (self.d / "user.json").write_text(f'{{"id":42,"login":"jane-smith"}}')
        (self.d / "acme").mkdir()
        self.o, self.w = self.d / "acme/widgets.git", self.d / "work"
        self.git(self.d, "init", "-q", "--bare", "-b", "main", str(self.o))
        self.git(self.d, "clone", "-q", str(self.o), str(self.w))
        self.commit("a")
        self.git(self.w, "push", "-q", "origin", "main")
        self.git(self.w, "switch", "-q", "-c", "feat")
        self.commit("f")
        self.git(self.w, "push", "-q", "origin", "feat")
        self.git(self.w, "switch", "-q", "main")

    def tearDown(self):
        self.t.cleanup()

    def git(self, cwd, *args):
        return subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name):
        (self.w / name).write_text(name)
        self.git(self.w, "add", name)
        self.git(self.w, "commit", "-q", "-m", name)

    def move_main(self):
        self.commit("m")
        self.git(self.w, "push", "-q", "origin", "main")

    def tip(self):
        return self.git(self.o, "rev-parse", "refs/heads/feat")

    def land(self, wait="0"):
        return subprocess.run([sys.executable, str(SCRIPT), "7", "--repo", "acme/widgets", "--wait", wait, "--interval", "0.1"], env=self.env,
                              cwd=self.w, capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def calls(self):
        return (self.d / "calls.log").read_text().splitlines()

    def merges(self):
        return [c for c in self.calls() if "pr merge" in c]

    def test_behind_pr_rebased_once_and_merged_at_new_head(self):
        old = self.tip()
        self.move_main()
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stderr)
        new = self.tip()
        self.assertNotEqual(new, old)
        self.assertEqual(self.git(self.o, "rev-parse", f"{new}^"), self.git(self.o, "rev-parse", "main"))
        (m,) = self.merges()
        self.assertIn(f"--match-head-commit {new}", m)
        self.assertIn(f"--author-email {NOREPLY}", m)
        self.assertIn("--squash", m)
        self.assertEqual(self.git(self.o, "rev-list", "--count", "main..feat"), "1")

    def test_not_behind_never_rebased(self):
        old = self.tip()
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.tip(), old)
        (m,) = self.merges()
        self.assertIn(f"--match-head-commit {old}", m)
        self.assertIn(f"--author-email {NOREPLY}", m)

    def test_missing_address_fails_closed(self):
        self.move_main()
        old = self.tip()
        for body in (None, "{}", '{"id":42}', "not json"):
            (self.d / "user.json").unlink(missing_ok=True)
            if body is not None:
                (self.d / "user.json").write_text(body)
            r = self.land()
            self.assertEqual(r.returncode, 1, body)
            self.assertIn("noreply", r.stderr)
        self.assertEqual(self.merges(), [])
        self.assertEqual(self.tip(), old)  # no rebase before the address is known

    def test_conflicting_rebase_refuses(self):
        self.git(self.w, "switch", "-q", "-c", "x", "main")
        (self.w / "f").write_text("other")
        self.git(self.w, "add", "f")
        self.git(self.w, "commit", "-q", "-m", "clash")
        self.git(self.w, "push", "-q", "origin", "x:main")
        old = self.tip()
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("rebase failed", r.stderr)
        self.assertEqual((self.tip(), self.merges()), (old, []))
        # original branch restored, no rebase left in progress
        self.assertEqual(self.git(self.w, "rev-parse", "--abbrev-ref", "HEAD"), "x")
        self.assertFalse((self.w / ".git/rebase-merge").exists() or (self.w / ".git/rebase-apply").exists())

    def test_head_moved_between_judge_and_merge_no_merge(self):
        (self.d / "movehead").write_text(
            f'cd "{self.w}" && git switch -q feat && echo z > z && git add z && '
            f'git -c user.name=J -c user.email=j@example.com commit -q -m z && git push -q origin feat && git switch -q main\n')
        old = self.tip()
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("head moved", r.stderr)
        self.assertNotEqual(self.tip(), old)
        self.assertEqual(self.merges(), [])

    def test_fork_head_refused(self):
        self.move_main()
        (self.d / "fork").write_text("")
        old = self.tip()
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("fork", r.stderr)
        self.assertEqual((self.tip(), self.merges()), (old, []))

    def test_push_refused_when_head_moved(self):
        self.move_main()
        (self.d / "oldsha").write_text("0" * 40)
        old = self.tip()
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("push refused", r.stderr)
        self.assertEqual((self.tip(), self.merges()), (old, []))
        self.assertEqual(self.git(self.w, "rev-parse", "--abbrev-ref", "HEAD"), "main")

    def test_rebase_commit_uses_noreply_committer(self):
        self.move_main()
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.git(self.o, "log", "-1", "--format=%ce", "feat"), NOREPLY)

    def test_merge_failure_exits_1(self):
        (self.d / "mergefail").write_text("")
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("merge failed", r.stderr)

    def test_wrong_remote_refused(self):
        self.move_main()
        self.git(self.w, "remote", "set-url", "origin", str(self.d / "elsewhere.git"))
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("not acme/widgets", r.stderr)
        self.assertEqual(self.merges(), [])

    def test_stale_old_head_after_push_keeps_polling(self):
        self.move_main()
        old = self.tip()
        (self.d / "stale").write_text(f"3:{old}")  # poll after our push still reports the old head once
        r = self.land("5")
        self.assertEqual(r.returncode, 0, r.stderr)
        (m,) = self.merges()
        self.assertIn(f"--match-head-commit {self.tip()}", m)
        self.assertNotEqual(self.tip(), old)

    def test_lookalike_remote_refused(self):
        self.move_main()
        self.git(self.w, "remote", "set-url", "origin", "https://github.com/evilacme/widgets.git")
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("not acme/widgets", r.stderr)

    def test_dirty_tree_refused(self):
        self.move_main()
        (self.w / "a").write_text("dirty")
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("dirty", r.stderr)
        self.assertEqual(self.merges(), [])


if __name__ == "__main__":
    unittest.main()
