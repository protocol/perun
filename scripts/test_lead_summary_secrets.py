"""The terminal view of review_checks.sh (lead_summary.py): a leaked secret stands on top, one line per file and line."""
import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
import lead_summary  # noqa: E402


def row(tool, rule, file, line, **more):
    return {"tool": tool, "rule": rule, "file": file, "line": line, "message": "m", **more}


def screen(rows):
    out = lead_summary.terminal(rows, "acme", "2 files", "", "", "", "leads.json")
    start = next(i for i, text in enumerate(out) if text.startswith("Worst "))
    return out, out[start], out[start + 1:-1]


class LeakedSecret(unittest.TestCase):
    def test_level_from_the_rule_name(self):
        levels = [lead_summary.rank(row("secret-exposure", f"exposure-p{n}", "c.py", 1)) for n in range(5)]
        self.assertEqual(levels, [3, 2, 1, 0, 0])

    def test_on_top_of_the_worst_ten(self):
        rows = [row("bandit", "B602", "app.py", n, severity="high") for n in range(3, 15)]
        rows.append(row("secret-exposure", "exposure-p0", "conf.py", 2))
        out, _, worst = screen(rows)
        self.assertTrue(worst[0].startswith("  critical  conf.py:2  secret-exposure/exposure-p0:"), worst[0])
        self.assertIn("13 findings: 1 critical, 12 high.", out[0])


class OneLinePerPlace(unittest.TestCase):
    def test_two_secrets_take_two_lines(self):
        tools = ("gitleaks", "gitleaks-history", "trufflehog", "detect-secrets", "secret-exposure")
        rows = [row(t, "exposure-p0" if t == "secret-exposure" else "key", "conf.py", n, severity="high") for n in (1, 2) for t in tools]
        rows += [row("bandit", "B602", "app.py", n, severity="high") for n in range(3, 15)]
        out, title, worst = screen(rows)
        self.assertEqual(len(worst), 10)
        self.assertEqual(sum(" conf.py:" in text for text in worst), 2, worst)
        self.assertTrue(worst[0].endswith("(5 findings here, from 3 tools)"), worst[0])
        self.assertIn("22 findings: ", out[0])
        self.assertTrue(title.startswith("Worst 10 of 14 places (22 findings"), title)

    def test_rows_without_a_line_stay_apart(self):
        _, title, worst = screen([row("a", "r", "x.txt", 0), row("b", "r", "x.txt", 0)])
        self.assertEqual(len(worst), 2)
        self.assertTrue(title.startswith("Worst 2 of 2 findings"), title)


if __name__ == "__main__":
    unittest.main()
