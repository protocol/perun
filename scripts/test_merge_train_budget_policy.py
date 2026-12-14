"""merge_train.py verify takes its default --budget-min from policy train_budget_min, the source train_land.sh reads."""
import io, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"))
import merge_train  # noqa: E402


def budget(policy, *flag, env=None):
    with tempfile.TemporaryDirectory() as d:
        pf = Path(d) / "policy.json"
        pf.write_text(json.dumps(policy))
        with mock.patch.dict(os.environ, {"PERUN_POLICY": str(pf), "TRAIN_BUDGET_MIN": "", **(env or {})}):
            a = merge_train.build_parser().parse_args(["verify", "--base", "main", "--verify-cmd", "t", *flag])
            merge_train.resolve_budget(a)
            return a.budget_min


class BudgetPolicy(unittest.TestCase):
    def test_policy_value_used_without_flag(self):
        self.assertEqual(budget({"train_budget_min": 17}), 17)

    def test_flag_wins(self):
        self.assertEqual(budget({"train_budget_min": 17}, "--budget-min", "3"), 3)

    def test_env_matches_train_land(self):
        self.assertEqual(budget({"train_budget_min": 17}, env={"TRAIN_BUDGET_MIN": "5"}), 5)

    def test_zero_is_off_from_each_source(self):
        self.assertEqual(budget({"train_budget_min": 17}, "--budget-min", "0"), 0)
        self.assertEqual(budget({"train_budget_min": 17}, env={"TRAIN_BUDGET_MIN": "0"}), 0)
        self.assertEqual(budget({"train_budget_min": 0}), 0)

    def test_flag_beats_env(self):
        self.assertEqual(budget({"train_budget_min": 17}, "--budget-min", "3", env={"TRAIN_BUDGET_MIN": "5"}), 3)

    def test_bad_env_is_usage_error(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"TRAIN_BUDGET_MIN": "abc"}):
            rc = merge_train.run(["verify", "--base", "main", "--verify-cmd", "t"], out=out)
        self.assertEqual(rc, merge_train.ERROR)
        self.assertIn("budget:", out.getvalue())

    def test_bad_policy_fails_closed(self):
        with self.assertRaises(ValueError):
            budget({"train_budget_min": "x"})


if __name__ == "__main__":
    unittest.main()
