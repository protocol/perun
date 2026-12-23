"""merge_train.py verify --scope takes its budget from policy train_scope_budgets and warns when it is below this host's recorded p95 stage times."""
import io, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"))
import merge_train  # noqa: E402

SCOPES = {"cheap": {"budget_min": 10, "stages": ["train-lint", "train-unit"]}}


def args(d, *flag, policy=None, rows=()):
    pf, tf = Path(d) / "policy.json", Path(d) / "t.tsv"
    pf.write_text(json.dumps({"train_budget_min": 60, "train_scope_budgets": SCOPES} if policy is None else policy))
    tf.write_text("".join(f"t\ttrain\t{n}\t{w}\t0\t0\tcmd\t{ok}\n" for n, w, ok in rows))
    with mock.patch.dict(os.environ, {"PERUN_POLICY": str(pf), "TRAIN_BUDGET_MIN": ""}):
        a = merge_train.build_parser().parse_args(["verify", "--base", "main", "--verify-cmd", "t", *flag])
        merge_train.resolve_budget(a)
        return a, str(tf)


class ScopeBudget(unittest.TestCase):
    def test_scope_budget_replaces_full_suite_number(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(args(d, "--scope", "cheap")[0].budget_min, 10)
            self.assertEqual(args(d)[0].budget_min, 60)

    def test_flag_beats_scope(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(args(d, "--scope", "cheap", "--budget-min", "4")[0].budget_min, 4)

    def test_unknown_scope_fails_closed(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            args(d, "--scope", "nope")

    def test_bad_scope_policy_fails_closed(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            args(d, policy={"train_scope_budgets": {"x": {"budget_min": "9", "stages": ["a"]}}})

    def test_warns_when_budget_below_p95_sum(self):
        rows = [("train-lint", 120, 1)] * 5 + [("train-unit", 840 + i, 1) for i in range(20)] + [("train-browser", 9999, 1)]
        with tempfile.TemporaryDirectory() as d:
            a, tf = args(d, "--scope", "cheap", rows=rows)
            w = merge_train.budget_warning(a, tf)
        self.assertIn("predicted 16 min", w)  # (120 + p95 of 840..859 = 858) s; train-browser is out of scope
        self.assertIn("> 10 min budget", w)

    def test_no_warning_when_budget_fits(self):
        with tempfile.TemporaryDirectory() as d:
            a, tf = args(d, "--scope", "cheap", rows=[("train-lint", 60, 1), ("train-unit", 60, 1)])
            self.assertIsNone(merge_train.budget_warning(a, tf))

    def test_failed_runs_ignored_and_missing_stage_is_not_guessed(self):
        with tempfile.TemporaryDirectory() as d:
            a, tf = args(d, "--scope", "cheap", rows=[("train-lint", 9999, 0), ("train-unit", 9999, 1)])
            w = merge_train.budget_warning(a, tf)
        self.assertIn("not checked", w)
        self.assertIn("train-lint", w)

    def test_no_record_warns_and_keeps_budget(self):
        with tempfile.TemporaryDirectory() as d:
            a, _ = args(d, "--scope", "cheap")
            self.assertIn("no recorded stage times", merge_train.budget_warning(a, str(Path(d) / "absent.tsv")))
            self.assertEqual(a.budget_min, 10)

    def test_unreadable_record_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            a, _ = args(d, "--scope", "cheap")
            with self.assertRaises(OSError):
                merge_train.budget_warning(a, d)  # a directory, not a file

    def test_run_prints_warning_and_unreadable_is_usage_error(self):
        with tempfile.TemporaryDirectory() as d:
            _, tf = args(d, rows=[("train-unit", 7200, 1)])
            env = {"PERUN_POLICY": str(Path(d) / "policy.json"), "TRAIN_BUDGET_MIN": "", "PIPELINE_TIMINGS": tf}
            with mock.patch.dict(os.environ, env), mock.patch.object(merge_train, "Train", side_effect=RuntimeError("stop")):
                out = io.StringIO()
                with self.assertRaises(RuntimeError):
                    merge_train.run(["verify", "--base", "main", "--verify-cmd", "t"], out=out)
                self.assertIn("WARN: predicted 120 min", out.getvalue())
                os.environ["PIPELINE_TIMINGS"] = d
                out = io.StringIO()
                self.assertEqual(merge_train.run(["verify", "--base", "main", "--verify-cmd", "t"], out=out), merge_train.ERROR)
                self.assertIn("stage times:", out.getvalue())

    def test_p95_is_nearest_rank_not_max_exact(self):
        rows = [("train-lint", 60, 1)] + [("train-unit", 600, 1)] * 19 + [("train-unit", 6000, 1)]
        with tempfile.TemporaryDirectory() as d:
            a, tf = args(d, "--scope", "cheap", "--budget-min", "10", rows=rows)
            self.assertIn("predicted 11 min", merge_train.budget_warning(a, tf))  # (60 + 600) s, not the 6000 s max
            a.budget_min = 11  # pred == budget exactly: no warning; the max (101 min) would warn
            self.assertIsNone(merge_train.budget_warning(a, tf))

    def test_single_row_is_its_own_p95(self):
        with tempfile.TemporaryDirectory() as d:
            a, tf = args(d, "--scope", "cheap", "--budget-min", "1", rows=[("train-lint", 60, 1), ("train-unit", 120, 1)])
            self.assertIn("predicted 3 min", merge_train.budget_warning(a, tf))

    def test_empty_record_is_not_checked(self):
        with tempfile.TemporaryDirectory() as d:
            a, tf = args(d, "--scope", "cheap")
            self.assertIn("no recorded stage times for train-lint, train-unit", merge_train.budget_warning(a, tf))

    def test_non_numeric_nan_and_negative_rows_are_skipped(self):
        good = [("train-lint", 60, 1), ("train-unit", 120, 1)]
        with tempfile.TemporaryDirectory() as d:
            a, tf = args(d, "--scope", "cheap", "--budget-min", "1", rows=good + [("train-unit", "abc", 1), ("train-unit", "nan", 1), ("train-unit", "inf", 1), ("train-unit", -5, 1)])
            self.assertIn("predicted 3 min", merge_train.budget_warning(a, tf))
            a, tf = args(d, "--scope", "cheap", rows=[("train-lint", 60, 1), ("train-unit", "nan", 1)])
            w = merge_train.budget_warning(a, tf)
            self.assertIn("not checked", w)
            self.assertIn("train-unit", w)

    def test_run_unknown_scope_is_usage_error(self):
        with tempfile.TemporaryDirectory() as d:
            args(d)
            with mock.patch.dict(os.environ, {"PERUN_POLICY": str(Path(d) / "policy.json"), "TRAIN_BUDGET_MIN": ""}):
                out = io.StringIO()
                self.assertEqual(merge_train.run(["verify", "--base", "main", "--verify-cmd", "t", "--scope", "nope"], out=out), merge_train.ERROR)
                self.assertIn("budget:", out.getvalue())

    def test_empty_scope_key_and_duplicate_stages_fail_closed(self):
        for bad in ({"": {"budget_min": 1, "stages": ["a"]}}, {"x": {"budget_min": 1, "stages": ["a", "a"]}}):
            with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
                args(d, policy={"train_scope_budgets": bad})


if __name__ == "__main__":
    unittest.main()
