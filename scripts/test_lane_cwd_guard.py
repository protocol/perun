"""lane_cwd_guard.py denies a lane's write in the main checkout (a resumed lane whose worktree is gone) and nothing else."""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/lane_cwd_guard.py"


def git(*a, cwd):
    subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *a], cwd=cwd, check=True,
                   capture_output=True, env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})


def run(payload, **env):
    e = {**os.environ, **env}
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True, text=True, env=e)
    return p.returncode, p.stdout


class LaneCwdGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.main = os.path.realpath(os.path.join(cls.tmp.name, "main"))
        os.mkdir(cls.main)
        git("init", "-q", cwd=cls.main)
        git("commit", "-q", "--allow-empty", "-m", "x", cwd=cls.main)
        cls.wt = os.path.join(cls.tmp.name, "wt")
        git("worktree", "add", "-q", "-b", "lane", cls.wt, cwd=cls.main)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.state = tempfile.TemporaryDirectory()
        self.env = {"LANE_CWD_GUARD_STATE_DIR": self.state.name}

    def tearDown(self):
        self.state.cleanup()

    def denied(self, payload, **env):
        rc, out = run(payload, **{**self.env, **env})
        self.assertEqual(rc, 0)
        return bool(out) and json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"

    def edit(self, d, agent="a1", rel=False):
        fp = "new/f.txt" if rel else os.path.join(d, "new", "f.txt")
        p = {"tool_name": "Write", "cwd": d, "tool_input": {"file_path": fp}}
        return {**p, "agent_id": agent} if agent else p

    def bash(self, cwd, cmd, agent="a1"):
        return {"tool_name": "Bash", "agent_id": agent, "cwd": cwd, "tool_input": {"command": cmd}}

    def lane(self, agent="a1"):
        """The lane's first call, made inside its linked worktree: records it."""
        self.assertFalse(self.denied(self.edit(self.wt, agent)))

    def test_recorded_lane_write_in_main_checkout_denied(self):
        self.lane()
        self.assertTrue(self.denied(self.edit(self.main)))
        self.assertTrue(self.denied(self.bash(self.main, "git add f.txt")))
        self.assertTrue(self.denied(self.bash(self.main, "git -c core.x=1 commit -m x")))

    def test_subagent_never_in_worktree_allowed_in_main(self):
        self.assertFalse(self.denied(self.edit(self.main)))
        self.assertFalse(self.denied(self.bash(self.main, "git add f.txt")))

    def test_lane_write_in_own_worktree_allowed(self):
        self.lane()
        self.assertFalse(self.denied(self.edit(self.wt)))
        self.assertFalse(self.denied(self.bash(self.wt, "git add f.txt")))

    def test_git_dash_C_and_cd_target_evaluated(self):
        self.lane()
        self.assertFalse(self.denied(self.bash(self.main, f"git -C {self.wt} add f.txt")))
        self.assertFalse(self.denied(self.bash(self.main, f"cd {self.wt} && git add f.txt")))
        self.assertTrue(self.denied(self.bash(self.wt, f"git -C {self.main} add f.txt")))
        self.assertTrue(self.denied(self.bash(self.wt, f"cd {self.main} && git commit -m x")))

    def test_relative_file_path_joined_with_cwd(self):
        self.lane()
        self.assertTrue(self.denied(self.edit(self.main, rel=True)))
        self.assertFalse(self.denied(self.edit(self.wt, rel=True)))

    def test_read_only_and_unparseable_bash_allowed(self):
        self.lane()
        for c in ("git status && ls", "git stash list", "git stash show", "git add 'unterminated"):
            self.assertFalse(self.denied(self.bash(self.main, c)), c)

    def test_submodule_and_non_repo_allowed(self):
        self.lane()
        sub = os.path.join(self.tmp.name, "sub")
        os.makedirs(sub)
        Path(sub, ".git").write_text("gitdir: ../main/.git/modules/sub\n")
        self.assertFalse(self.denied(self.edit(sub)))
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(self.denied(self.edit(os.path.realpath(d))))

    def test_main_session_allowed(self):
        self.lane()
        self.assertFalse(self.denied(self.edit(self.main, agent=None)))

    def test_off_switch_and_bad_input_fail_open(self):
        self.lane()
        self.assertFalse(self.denied(self.edit(self.main), PERUN_LANE_CWD_GUARD="off"))
        self.assertEqual(run({}, **self.env), (0, ""))
        p = subprocess.run([sys.executable, str(HOOK)], input="{", capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_every_command_segment_checked(self):
        self.lane()
        for c in ("git status && git add f", "ls; git commit -m x", "/usr/bin/git add f", "env K=V git add f",
                  "true || git reset --hard"):
            self.assertTrue(self.denied(self.bash(self.main, c)), c)
        self.assertFalse(self.denied(self.bash(self.main, f"cd {self.wt} && git status && git add f")))
        self.assertTrue(self.denied(self.bash(self.wt, f"cd {self.main} && git status && git add f")))
        self.assertFalse(self.denied(self.bash(self.main, "echo git add f")))

    def test_newline_heredoc_subshell_switch(self):
        self.lane()
        self.assertTrue(self.denied(self.bash(self.main, "git status\ngit add f")))
        self.assertFalse(self.denied(self.bash(self.main, "cat <<EOF\nfoo; git add x\nEOF")))
        self.assertFalse(self.denied(self.bash(self.main, "git status <<EOF\ngit add x\nEOF")))
        self.assertFalse(self.denied(self.bash(self.wt, f"(cd {self.main} && ls); git add f")))
        self.assertTrue(self.denied(self.bash(self.wt, f"(cd {self.main}); cd {self.main} && git add f")))
        self.assertTrue(self.denied(self.bash(self.main, "git switch b")))

    def test_symlinked_state_file_neither_trusted_nor_written(self):
        victim = Path(self.tmp.name, "victim")
        os.symlink(victim, Path(self.state.name, "a1"))
        self.lane()  # record attempt hits O_NOFOLLOW
        self.assertFalse(victim.exists())
        self.assertFalse(self.denied(self.edit(self.main)))  # a planted symlink is no record

    def test_symlinked_state_dir_ignored(self):
        real = Path(self.tmp.name, "realstate")
        real.mkdir()
        Path(real, "a1").write_text("")
        link = Path(self.tmp.name, "linkstate")
        os.symlink(real, link)
        self.env = {"LANE_CWD_GUARD_STATE_DIR": str(link)}
        self.assertFalse(self.denied(self.edit(self.main)))
        self.lane("a2")
        self.assertFalse(Path(real, "a2").exists())

    def test_foreign_owned_state_dir_untrusted(self):
        spec = importlib.util.spec_from_file_location("lcg", HOOK)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertTrue(m._trusted(self.state.name))
        with mock.patch.object(m.os, "getuid", return_value=os.getuid() + 1):
            self.assertFalse(m._trusted(self.state.name))

    def test_state_dir_mode_0700_file_0600(self):
        self.env = {"LANE_CWD_GUARD_STATE_DIR": os.path.join(self.state.name, "sub")}
        self.lane()
        self.assertEqual(stat.S_IMODE(os.stat(self.env["LANE_CWD_GUARD_STATE_DIR"]).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.env["LANE_CWD_GUARD_STATE_DIR"], "a1")).st_mode), 0o600)

    def test_unwritable_state_dir_still_denies_existing_record(self):
        self.lane()
        os.chmod(self.state.name, 0o500)
        try:
            self.assertTrue(self.denied(self.edit(self.main)))
        finally:
            os.chmod(self.state.name, 0o700)

    def test_stale_state_pruned(self):
        self.lane("old")
        f = Path(self.state.name, "old")
        os.utime(f, (1, 1))
        self.lane("new")
        self.assertFalse(f.exists())


if __name__ == "__main__":
    unittest.main()
