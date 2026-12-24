#!/usr/bin/env python3
"""Tests: report_contract_lint.py accepts correct lines it used to refuse, and `--fix` corrects a kept draft (made-up files)."""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LINT = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/report_contract_lint.py"
OK = "ok: emit this exact draft as your final answer, verbatim\n"
PAD = "x = 1\n" * 6
FILES = {
    "src/app.py": "a\nrun(escape(x))\nc\n",
    "send.py": "def h(to):\n" + PAD + "    result = courier.dispatch(subject=s, text=b)\n" + PAD + "    # courier.later is only a word here\n",
    "web.js": "const a = 1\n" + PAD + 'web.use(quill("dev"))\n' + PAD + 'web.use(morgan("dev"))\n' + PAD + "const l = pino()\n"
              + PAD + "const w = winston.make()\n" + PAD + "access_log(req)\n",
    "routes.js": PAD + 'app.get("/reports", listReports)\n' + PAD + 'items.post("/reports", saveReports)\n',
    "routes.py": PAD + '@app.post("/reports")\n' + PAD,
    "head.py": PAD + "async def forward(payload):\n" + PAD,
    "Head.java": PAD + "public void forward(Payload p) {\n" + PAD,
}
SECTIONS = ("## Per-standard table\n| Item | Status | Basis | Files | Negative |\n|---|---|---|---|---|\n| A | pass | tool:semgrep | src/app.py:1 | |\n\n"
            "## NOT CHECKED\n- none\n\n## NOT RUN\n- zap: no target\n\n## Static vs runtime\nneeds deploy.\n\n## Dependencies\nread.\n\n"
            "## Route inventory\n- GET /a src/app.py:1 auth=none rate-limit=no\n")


def report(findings="", extra="", sections=SECTIONS):
    return "# Audit\n\n## Findings\n" + findings + "\n" + sections + ("\n## Notes\n" + extra if extra else "")


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        for n, text in FILES.items():
            (self.root / n).parent.mkdir(exist_ok=True)
            (self.root / n).write_text(text)
        (self.root / "tmp").mkdir()  # the lint's own temporary folder, so no other test's drafts are in it
        self.draft = self.root / "tmp" / ("rcl-" + hashlib.sha256(str(self.root.resolve()).encode()).hexdigest()[:16] + ".md")

    def run_lint(self, *args, text=""):
        return subprocess.run([sys.executable, "-I", str(LINT), *args, "--root", str(self.root)], input=text, capture_output=True, text=True,
                              env=dict(os.environ, TMPDIR=str(self.root / "tmp")))

    def check(self, text):
        p = self.run_lint("-", text=text)
        return p.returncode, p.stdout

    def passes(self, text):
        rc, out = self.check(text)
        self.assertEqual(rc, 0, out)

    def fails(self, text, rule):
        rc, out = self.check(text)
        self.assertEqual(rc, 1, out)
        self.assertIn(f": {rule}:", out)


class WrongComplaints(Base):
    def finding(self, cite, text, cls="ssrf"):
        return report(f"- [{cls}] {cite} high: {text}\n")

    def test_named_call_on_the_line_is_a_sink(self):
        self.passes(self.finding("send.py:8", "`courier.dispatch` sends to a member address"))
        self.passes(self.finding("send.py:8", "`dispatch()` sends to a member address"))
        self.passes(self.finding("web.js:8", "`quill` logs the token", "secret-in-log"))

    def test_naming_nothing_on_the_line_still_fails(self):
        self.fails(self.finding("send.py:8", "sends to a member address"), "finding-not-on-sink")
        self.fails(self.finding("send.py:8", "`postman.deliver` sends"), "finding-not-on-sink")
        self.fails(self.finding("send.py:15", "`courier.later` sends"), "finding-not-on-sink")  # word without `(`
        self.assertIn("name its call in backticks", self.check(self.finding("send.py:8", "x"))[1])
        # route registrations and function headers: a name there does not count
        for cite, name in (("routes.js:7", "app.get"), ("routes.js:14", "items.post"), ("routes.py:7", "app.post"),
                           ("head.py:7", "forward"), ("Head.java:7", "forward")):
            with self.subTest(cite=cite):
                self.fails(self.finding(cite, f"`{name}` forwards"), "finding-not-on-sink")

    def test_new_log_words(self):
        for line in (15, 22, 29, 36):
            with self.subTest(line=line):
                self.passes(self.finding(f"web.js:{line}", "logs the token", "secret-in-log"))

    def test_web_address_with_extension_is_not_a_file(self):
        self.passes(report(extra="\nThe form posts to `/my/settings.json`.\n"))
        for t in ("/Users/jane/notes.py", "/tmp/out.json", "/my/settings.json:3", "/etc/x.conf:2"):
            with self.subTest(t=t):
                self.fails(report(extra=f"\nSee `{t}`.\n"), "bad-citation")
        self.fails(report(extra=f"\nSee `{self.root}/src/app.py`.\n"), "bad-citation")  # exists on this computer

    def test_not_run_name_with_blanks_and_slashes(self):
        r = report().replace("- zap: no target", "- zap: no target\n- semgrep p/extra pack: timed out at 60s\n- `lint all/rules` — not installed")
        self.passes(r)  # the semgrep-backed pass stays
        self.fails(report().replace("- zap: no target", "- **semgrep**: not installed"), "pass-tool-not-run")  # emphasis is not part of the name
        for entry in ("semgrep p/extra pack", "semgrep p/extra pack:"):
            with self.subTest(entry=entry):
                self.fails(report().replace("- zap: no target", "- " + entry), "not-run-no-reason")

    def test_tool_with_a_longer_not_run_name_backs_no_pass(self):
        for entry, basis in (("npm audit: registry unreachable", "tool:npm-audit"), ("`npm audit`: offline", "tool:npm audit"),
                             ("semgrep (not installed): no binary", "tool:semgrep"), ("semgrep, trivy: not installed", "tool:trivy")):
            with self.subTest(entry=entry):
                self.fails(report().replace("- zap: no target", "- " + entry).replace("tool:semgrep", basis), "pass-tool-not-run")
        self.passes(report().replace("- zap: no target", "- cargo audit: no toolchain").replace("tool:semgrep", "tool:npm audit"))  # another tool
        self.fails(report().replace("- zap: no target", "- pip-audit"), "not-run-no-reason")  # the hyphen of a name starts no reason

    def test_missing_scan_is_not_a_claim(self):
        self.passes(report(extra="\nThe lock files were inventoried only. No vulnerability scan ran.\n"))
        self.passes(report(extra="\nThere is no vulnerability database here and no vulnerability-scanner.\n"))
        self.fails(report(extra="\nNo vulnerabilities found.\n"), "safety-claim")
        self.fails(report(extra="\nThere are no known risks.\n"), "safety-claim")
        for s in ("No vulnerability scan could be run (no network).", "There is no vulnerability scanning in CI."):
            with self.subTest(s=s):
                self.passes(report(extra=f"\n{s}\n"))
        for s in ("No vulnerability scan found anything.", "No vulnerability check failed.", "No vulnerability scan in CI found anything.",
                  "No vulnerability database lists these packages.", "There are no vulnerability reports."):
            with self.subTest(s=s):
                self.fails(report(extra=f"\n{s}\n"), "safety-claim")

    def test_claim_is_reported_on_its_own_line(self):
        text = report(extra="\nThe first line is fine.\nThere are no known risks.\n")
        self.assertIn(f":{len(text.splitlines())}: safety-claim:", self.check(text)[1])


class Fix(Base):
    GOOD = report("- [other] src/app.py:1 low: y\n")

    def send(self, text, parts=3):
        lines = text.splitlines(keepends=True)
        n = len(lines) // parts
        for k in range(parts):
            chunk = "".join(lines[k * n:] if k == parts - 1 else lines[k * n:(k + 1) * n])
            self.assertEqual(self.run_lint("--part", str(k + 1), text=chunk).returncode, 0)
        return self.run_lint("--done")

    def number(self, text, needle):
        return next(i for i, l in enumerate(text.splitlines(), 1) if needle in l)

    def test_two_wrong_lines_fixed_at_once(self):
        bad = self.GOOD.replace("src/app.py:1 low", "src/gone.py:1 low").replace("needs deploy.", "There are no known risks.")
        a, b = self.number(bad, "gone.py"), self.number(bad, "known risks")
        p = self.send(bad)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn(f"\n{a} now: - [other] src/gone.py:1 low: y\n", "\n" + p.stderr)
        self.assertIn(f"\n{b} now: There are no known risks.\n", p.stderr)
        self.assertIn("--fix", p.stderr)
        self.assertNotIn("add missing sections", p.stderr)
        self.assertTrue(self.draft.exists())
        p = self.run_lint("--fix", text=f"{a}: - [other] src/app.py:1 low: y\n")  # one still wrong
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertEqual(p.stdout.count("\n"), 1, p.stdout)
        self.assertIn(f":{b}: safety-claim", p.stdout)
        self.assertTrue(self.draft.exists())
        p = self.run_lint("--fix", text=f"{b}: needs deploy.\n")
        self.assertEqual((p.returncode, p.stdout), (0, OK), p.stderr)
        self.assertIn(f"{b} was: There are no known risks.\n{b} new: needs deploy.\n", p.stderr)
        self.assertFalse(self.draft.exists())

    def test_insert_remove_and_append_do_not_shift(self):
        sections = SECTIONS.replace("## Dependencies\nread.\n\n", "")
        bad = report("- [other] src/gone.py:1 low: y\nstray no known risks.\n", sections=sections)
        a, end = self.number(bad, "gone.py"), len(bad.splitlines())
        p = self.send(bad)
        self.assertIn(f"add missing sections as line {end + 1}\n", p.stderr)
        self.assertNotIn("\n1 now:", "\n" + p.stderr)
        fixes = (f"{end + 1}: ## Dependencies\n{a}: - [other] src/app.py:1 low: one\n{a}:   indented, kept\n{a + 1}:\n"
                 f"{end + 1}: read.\n{end + 1}:\n")
        p = self.run_lint("--fix", text=fixes)
        self.assertEqual((p.returncode, p.stdout), (0, OK), p.stderr)
        self.assertIn(f"{a + 1} removed\n", p.stderr)
        self.assertIn(f"{end + 1} added: ## Dependencies\n", p.stderr)

    def test_result_of_fix_is_exact(self):
        bad = report("- [other] src/gone.py:1 low: y\nstray\n", extra="\nsafe to deploy\n")
        a, s = self.number(bad, "gone.py"), self.number(bad, "safe to deploy")
        self.send(bad)
        end = len(bad.splitlines())
        p = self.run_lint("--fix", text=f"{a}: one\n{a}:   two\n{a + 1}:\n{end + 1}: tail\n")
        self.assertEqual(p.returncode, 1, p.stdout)  # the claim line was not sent
        want = bad.splitlines()
        want[a - 1:a + 1] = ["one", "  two"]
        self.assertEqual(self.draft.read_text().splitlines(), want + ["tail"])
        self.assertIn(f"{s} now: safe to deploy", p.stderr)

    def test_lines_are_counted_as_lint_counts_them(self):
        bad = self.GOOD.replace("needs deploy.", "needs deploy.\x0cmore\u2028and more\nThere are no known risks.")
        n = self.number(bad, "known risks")
        p = self.send(bad)
        self.assertIn(f"{n} now: There are no known risks.", p.stderr)
        p = self.run_lint("--fix", text=f"{n}: fine.\n")
        self.assertEqual((p.returncode, p.stdout), (0, OK), p.stderr)

    def test_long_lines_are_cut(self):
        p = self.send(report(extra="\nsafe to deploy " + "y" * 300 + "\n"))
        self.assertIn("now: safe to deploy " + "y" * 145 + "\n", p.stderr)
        n = len(self.draft.read_text().splitlines())
        p = self.run_lint("--fix", text=f"{n}: safe to deploy {'z' * 300}\n")
        self.assertIn(f"{n} was: safe to deploy " + "y" * 85 + "\n", p.stderr)
        self.assertIn(f"{n} new: safe to deploy " + "z" * 85 + "\n", p.stderr)

    def test_bad_input_changes_nothing(self):
        self.send(report(extra="\nsafe to deploy\n"))
        before = self.draft.read_bytes()
        n = len(before.decode().splitlines())
        for text in ("", "no number\n", "3 - x\n", "0: x\n", f"{n + 2}: x\n", f"{n}: fine.\nstray\n"):
            with self.subTest(text=text):
                p = self.run_lint("--fix", text=text)
                self.assertEqual((p.returncode, p.stdout), (2, ""), p.stderr)
                self.assertIn("nothing changed", p.stderr)
                self.assertEqual(self.draft.read_bytes(), before)

    def test_no_draft_and_part_1_starts_afresh(self):
        p = self.run_lint("--fix", text="1: x\n")
        self.assertEqual((p.returncode, p.stderr), (2, "no draft: send --part chunks first\n"))
        self.send(report(extra="\nsafe to deploy\n"))
        p = self.send(self.GOOD)
        self.assertEqual((p.returncode, p.stdout), (0, OK), p.stderr)

    def test_foreign_or_readable_draft_refused(self):
        self.send(report(extra="\nsafe to deploy\n"))
        self.draft.chmod(0o644)
        before = self.draft.read_bytes()
        p = self.run_lint("--fix", text="1: x\n")
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("refusing draft", p.stderr)
        self.assertEqual(self.draft.read_bytes(), before)
        target = self.root / "victim"
        target.write_text("keep")
        self.draft.unlink()
        self.draft.symlink_to(target)
        self.assertEqual((self.run_lint("--fix", text="1: x\n").returncode, target.read_text()), (2, "keep"))

    def test_fixed_draft_stays_private(self):
        self.send(report(extra="\nsafe to deploy\n"))
        n = len(self.draft.read_text().splitlines())
        self.run_lint("--fix", text=f"{n}: safe to ship\n")
        self.assertEqual(self.draft.stat().st_mode & 0o777, 0o600)
        self.assertEqual(sorted(self.draft.parent.iterdir()), [self.draft, Path(str(self.draft) + ".part")])


if __name__ == "__main__":
    unittest.main()
