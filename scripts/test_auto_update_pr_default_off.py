#!/usr/bin/env python3
"""perun_auto_update.py opens no update pull request unless a policy sets auto_update_pr to "on". Offline, with the set-up of test_auto_update_pr.py."""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_auto_update_pr as base  # noqa: E402  (the module, not its test class: importing the class would run its tests twice)


class DefaultOff(unittest.TestCase):
    setUp, tearDown, put, calls, branches = (getattr(base.AutoUpdatePrTests, n) for n in ("setUp", "tearDown", "put", "calls", "branches"))

    def test_no_policy_pushes_nothing_and_calls_no_gh(self):
        base.au.pr_step(self.proj)
        self.assertEqual(self.branches(), "")
        self.assertEqual(self.calls(), "")

    def test_on_pushes_the_branch_and_opens_the_request(self):
        (self.proj / ".perun").mkdir()
        (self.proj / ".perun/policy.json").write_text('{"auto_update_pr": "on"}')
        base.au.pr_step(self.proj)
        self.assertIn("perun/update-v1.1.0", self.branches())
        self.assertIn("pr create --head perun/update-v1.1.0", self.calls())

    def test_the_warning_is_no_order_to_the_agent(self):
        w = base.au.behind_warn(self.proj)
        self.assertIn("do not commit, push or open a pull request", w)
        self.assertNotIn("open/merge", w)


if __name__ == "__main__":
    unittest.main()
