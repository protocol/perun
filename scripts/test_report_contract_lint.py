#!/usr/bin/env python3
"""Tests: report_contract_lint.py passes a clean report and fails one seeded negative per rule, plus paraphrased safety claims."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LINT = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/report_contract_lint.py"
HEAD = "| Item | Status | Basis | Files | Negative |\n|---|---|---|---|---|\n"
ROWS = {
    "tool": "| A1 | pass | tool:semgrep | src/app.py:2 | |\n",
    "guided": "| A2 | pass | guided:g1-07 | src/app.py | `run(escape(x))` |\n",
    "nc": "| A3 | not-checked | tool:zap | | |\n",
}
TAIL = "\n## NOT CHECKED\n- A3: needs runtime\n\n## NOT RUN\n- zap: no running target\n\n## Static vs runtime\nWAF needs a deployed system.\n\n## Dependencies\nLockfile read.\n"


def report(rows=ROWS["tool"] + ROWS["guided"] + ROWS["nc"], tail=TAIL, extra=""):
    return "# Audit\n\n## Per-standard table\n" + HEAD + rows + extra + tail


def lint(text):
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "src").mkdir()
        (Path(d) / "src/app.py").write_text("a\nb\nc\n")
        r = Path(d) / "report.md"
        r.write_text(text)
        p = subprocess.run([sys.executable, str(LINT), str(r), "--root", d], capture_output=True, text=True)
        return p.returncode, p.stdout


class Contract(unittest.TestCase):
    def bad(self, text, rule):
        rc, out = lint(text)
        self.assertEqual(rc, 1, out)
        self.assertIn(f": {rule}:", out)

    def test_clean_positive(self):
        self.assertEqual(lint(report()), (0, "ok\n"))

    def test_missing_sections(self):
        self.bad(report(tail=TAIL.replace("## NOT CHECKED", "## Other")), "missing-not-checked")
        self.bad(report(tail=TAIL.replace("## Static vs runtime", "## Other")), "missing-static-runtime")
        self.bad(report(tail=TAIL.replace("## Dependencies", "## Other")), "missing-dependencies")
        self.bad("# Audit\n" + TAIL, "missing-table")

    def test_unstatused_item(self):
        self.bad(report(extra="| A4 | | tool:semgrep | | |\n"), "unstatused-item")

    def test_missing_cited_path_and_line(self):
        self.bad(report(extra="| A4 | fail | tool:semgrep | src/nope.py:1 | |\n"), "bad-citation")
        self.bad(report(extra="| A4 | fail | tool:semgrep | src/app.py:99 | |\n"), "bad-citation")
        self.bad(report(extra="See `src/gone.py:3` for details.\n"), "bad-citation")

    def test_guided_pass_needs_files_and_negative(self):
        self.bad(report(extra="| A4 | pass | guided:g1-08 | | `x` |\n"), "guided-pass-no-files")
        self.bad(report(extra="| A4 | pass | guided:g1-08 | src/app.py | none |\n"), "guided-pass-no-negative")

    def test_pass_for_tool_not_run(self):
        self.bad(report(extra="| A4 | pass | tool:zap | | |\n"), "pass-tool-not-run")
        self.bad(report(extra="| A4 | pass | | | |\n"), "pass-no-check")

    def test_too_many_not_checked(self):
        rows = ROWS["tool"] + "| B | not-checked | | | |\n" * 2
        self.bad(report(rows=rows), "too-many-not-checked")
        # a NOT RUN reason excuses them
        self.assertEqual(lint(report(rows=ROWS["tool"] + ROWS["nc"] * 2))[0], 0)

    def test_safety_claim_and_paraphrases(self):
        for s in ["No vulnerabilities were found.", "The app is secure.", "This is completely safe.",
                  "The codebase appears hardened against injection.", "Zero security issues remain.",
                  "Safe to deploy.", "The service is vulnerability-free.", "Nothing exploitable here.",
                  "It is compliant with OWASP ASVS.", "No issues were identified."]:
            with self.subTest(s=s):
                self.bad(report(extra=s + "\n"), "safety-claim")

    def test_negated_and_quoted_text_not_a_claim(self):
        self.assertEqual(lint(report(extra="This report does not say the app is secure. `is_safe = True`\n"))[0], 0)


if __name__ == "__main__":
    unittest.main()
