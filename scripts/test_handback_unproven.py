#!/usr/bin/env python3
"""A lane that wrote code, left it uncommitted and cannot be checked must reach the main session as "not proven
finished": handback_cap (SubagentStop) leaves a note, the next reply_cap UserPromptSubmit prints it once.
Throwaway repos under a temp dir only; no network."""
import json, os, subprocess, sys, tempfile, unittest, unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_lane_worktree_reap import Base, git  # noqa: E402

S = HERE.parent / ".claude/skills/agentic-delivery/scripts"


class Unproven(Base):
    def run_hook(self, script, payload):
        env = dict(os.environ, XDG_CACHE_HOME=self.t + "/cache", HANDBACK_STATE_DIR=self.t + "/st",
                   HANDBACK_AUDIT_LEDGER="off", PERUN_BACKGROUND_GUARD="warn",
                   CLAUDE_USER_SETTINGS=self.t + "/none.json")
        r = subprocess.run([sys.executable, str(S / script)], input=json.dumps(payload), capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def stop(self, path, tool="Write", agent="L1", typ="worker", times=1):
        tr = self.t + f"/{agent}.jsonl"
        Path(tr).write_text(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": tool, "input": {"command": path} if tool == "Bash" else {"file_path": path}}] * times}}) + "\n")
        self.run_hook("handback_cap.py", {"session_id": "S1", "agent_id": agent, "agent_type": typ, "cwd": self.repo,
                                          "agent_transcript_path": tr, "last_assistant_message": "status=VERIFIED"})

    def prompt(self):
        return self.run_hook("reply_cap.py", {"hook_event_name": "UserPromptSubmit", "session_id": "S1"})

    def test_uncommitted_code_in_a_shared_tree_reaches_the_next_prompt_once(self):
        Path(self.repo, "mine.py").write_text("x = 1\n")
        self.stop(self.repo + "/mine.py")
        self.stop(self.repo + "/mine.py")
        out = self.prompt()
        self.assertEqual(out.count("not proven finished"), 1, out)
        self.assertIn("mine.py", out)
        self.assertNotIn("not proven finished", self.prompt())

    def test_the_note_is_still_true_after_the_main_session_committed_the_file(self):
        Path(self.repo, "late.py").write_text("x = 1\n")
        self.stop(self.repo + "/late.py")
        git(self.repo, "add", "late.py"); git(self.repo, "commit", "-qm", "late")
        out = self.prompt()
        self.assertIn("when it stopped", out)
        self.assertNotIn("are uncommitted", out)

    def test_a_committed_file_edited_many_times_is_looked_at_once(self):
        Path(self.repo, "often.py").write_text("x = 1\n"); git(self.repo, "add", "often.py"); git(self.repo, "commit", "-qm", "o")
        log = self.t + "/git.log"
        with unittest.mock.patch.dict(os.environ, {"GIT_TRACE": log}):
            self.stop(self.repo + "/often.py", times=5)
        self.assertEqual(sum(" status --porcelain -- " in x for x in Path(log).read_text().splitlines()), 1)

    def test_a_file_written_through_bash_counts(self):
        Path(self.repo, "sh.py").write_text("x = 1\n")
        self.stop(f"cd '{self.repo}' && cat > 'sh.py' <<'E'\nx = 1\nE", tool="Bash")
        self.assertIn("sh.py", self.prompt())

    def test_silent_for_read_only_committed_notes_and_reads(self):
        Path(self.repo, "r.py").write_text("x\n"); Path(self.repo, "notes.md").write_text("x\n")
        self.stop(self.repo + "/r.py", typ="security-reviewer")
        self.stop(self.repo + "/r.py", tool="Read", agent="L2")
        self.stop(self.repo + "/notes.md", agent="L3")
        Path(self.repo, "done.py").write_text("x\n"); git(self.repo, "add", "done.py"); git(self.repo, "commit", "-qm", "d")
        self.stop(self.repo + "/done.py", agent="L4")
        self.assertNotIn("not proven finished", self.prompt())


if __name__ == "__main__":
    unittest.main()
