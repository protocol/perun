#!/usr/bin/env python3
"""The `looked` warning: a message that asks a person for a fact, a file, access or a name and nowhere says what was
looked at is warned about. It never fails a draft, and a plain request for approval never warns."""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude/skills/communication-structure/scripts"))
import comms_lint  # noqa: E402

GUARD = os.path.join(ROOT, ".claude/skills/agentic-delivery/scripts/comms_guard.py")
ASKS = (
    "Can you send me the export config file?",
    "Could you give me access to the billing dashboard?",
    "Who owns the nightly import job?",
    "Do you know the name of the vendor contact?",
    "I need the production log from Tuesday.",
    "Please share the list of affected accounts.",
    "Jane, could you let me know which bucket holds the backups?",
)
QUIET = (
    "Please approve the release today.",
    "Please merge when ready.",
    "Can you review the pull request?",
    "Could you give me your approval by Friday?",
    "Please share your feedback on the draft.",
    "Let me know if you have questions.",
    "The import job failed twice; I restarted it.",
    "I searched the wiki and closed tickets. Can you send me the export config file?",
    "Not found in the repo or the tracker: who owns the nightly import job?",
    "Run `please send me the file` to reproduce.",
    "Please add two assertions.",
    "Please find attached the report.",
    "Please find the log below.",
    "Do you have any questions?",
    "Do you have a minute?",
    "Please tell me what you think.",
    "Please let me know what you think.",
    "Please share this with your team.",
    "Please point out anything that is wrong.",
    "Who is right?",
    "How do you know rather than guess?",
    "> Can you send me the export config file?\nSent it this morning.",
    "Can you confirm whether we can merge PR 12 today?",
    "Could you give this a review by Friday?",
    "Can you get this merged today?",
    "Please get this approved by Friday.",
    "Do you have capacity to review this?",
    "Please check whether this needs your sign-off.",
)


def looked(text, kind="message"):
    res = comms_lint.lint(kind, text)
    return res, [h for r in res["rules"] if r["rule"] == "looked" for h in r["hits"]]


class Looked(unittest.TestCase):
    def test_asks_warn_and_never_fail(self):
        for text in ASKS:
            res, hits = looked(text)
            self.assertEqual(len(hits), 1, text)
            self.assertTrue(res["ok"], text)
            self.assertIn("your own notes", hits[0]["fix"])

    def test_quiet(self):
        for text in QUIET:
            self.assertEqual(looked(text)[1], [], text)

    def test_readme_instructions_are_not_an_ask(self):
        self.assertEqual(looked("Please send the file to the server with `scp`.", "readme")[1], [])


class Guard(unittest.TestCase):
    def run_guard(self, tool, tool_input):
        p = subprocess.run([sys.executable, GUARD], input=json.dumps({"tool_name": tool, "tool_input": tool_input}),
                           capture_output=True, text=True, env={**os.environ, "PERUN_COMMS_GUARD": "", "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(p.returncode, 0)
        return p.stdout

    def test_chat_tool_fields(self):
        for field in ("message", "text"):
            out = self.run_guard("mcp__slack__slack_send_message", {field: ASKS[0]})
            self.assertIn("WARN looked", out)
            self.assertNotIn("permissionDecision", out)

    def test_linear_comment_that_is_otherwise_fine_still_warns(self):
        self.assertIn("WARN looked", self.run_guard("mcp__linear__save_comment", {"body": ASKS[2]}))

    def test_approval_request_is_silent(self):
        self.assertEqual(self.run_guard("mcp__slack__slack_send_message", {"message": QUIET[0]}), "")


if __name__ == "__main__":
    unittest.main()
