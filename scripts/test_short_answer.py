#!/usr/bin/env python3
"""review_checks.sh --full --short: the same rows in a file, at most 9,000 characters on the screen, and a break that is never quiet.

Runs /bin/bash (3.2 on macOS) against made-up projects with stand-in scanners. Needs git and python3; installs and fetches nothing.
"""
import collections
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
BANDIT = '#!/bin/sh\necho \'{"results": [{"filename": "run.py", "line_number": 1, "test_id": "B602"}]}\'\n'


class Base(unittest.TestCase):
    folder = "app"

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        self.app = self.tmp / self.folder
        for d in (self.tmp / "bin", self.tmp / "out", self.app, self.app / "sub"):
            d.mkdir()
        (self.app / "run.py").write_text("a = 1\n")
        (self.app / "sub/bad.sh").write_text("if then\n")  # a row of the first scanner
        for args in (("init", "-q"), ("add", "-A"), ("-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "commit", "-qm", "sample")):
            subprocess.run(["git", "-C", str(self.app), *args], check=True, capture_output=True)
        self.stub("bandit", BANDIT)
        self.script = SCRIPTS / "review_checks.sh"

    def stub(self, name, text):
        (self.tmp / "bin" / name).write_text(text)
        (self.tmp / "bin" / name).chmod(0o755)

    def run_checks(self, *flags, repo=None, cwd=None):
        env = {"PATH": f"{self.tmp / 'bin'}:/usr/bin:/bin:/usr/sbin", "DCR_USER_BIN": "", "HOME": str(self.tmp), "TMPDIR": str(self.tmp / "out"), "REVIEW_OFFLINE": "1"}
        proc = subprocess.run(["/bin/bash", str(self.script), *flags, *(["--repo", str(repo or self.app)] if cwd is None else [])], cwd=cwd or self.tmp, env=env,
                              capture_output=True, text=True, timeout=110, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        self.assertEqual(list((self.tmp / "out").glob("review.*")), [], "temp folder left behind")
        return proc

    def kept(self):
        found = list((self.tmp / "out").glob("review-leads.*"))
        self.assertEqual(len(found), 1, found)
        return found[0]

    def breaking(self, line, before):
        """Point self.script at a copy of the skill scripts that runs `line` just before the line that starts with `before`."""
        shutil.copytree(SCRIPTS, self.tmp / "skill/scripts", ignore=shutil.ignore_patterns("__pycache__"))
        self.script = self.tmp / "skill/scripts/review_checks.sh"
        text = self.script.read_text()
        self.assertEqual(text.count("\n" + before), 1, before)
        self.script.write_text(text.replace("\n" + before, "\n" + line + "\n" + before))


class Same(Base):
    def test_every_row_is_in_the_file_byte_for_byte(self):
        long, short = self.run_checks("--full"), self.run_checks("--full", "--short")
        self.assertEqual((long.returncode, short.returncode), (0, 0), short.stderr)
        ld = self.kept()
        self.assertEqual((ld / "leads.json").read_bytes(), long.stdout.encode())
        self.assertEqual(ld.stat().st_mode & 0o777, 0o700)
        self.assertEqual(short.stderr, "")
        log = (ld / "leads.log").read_text()
        self.assertEqual(log.splitlines(), long.stderr.splitlines())
        out, rows = short.stdout, json.loads(long.stdout)
        first = out.splitlines()[0]
        for part in (str(self.app), "scanned: 2 files", str(ld / "leads.json"), f"({len(rows)} rows"):
            self.assertIn(part, first)
        self.assertLessEqual(len(out), 9000)
        self.assertIn("1 x bandit/B602", out)
        self.assertIn("run.py:1", out)
        self.assertRegex(out, r"(?m)^Checks that ran: .*\bbandit\b")
        self.assertRegex(out, r"(?m)^- semgrep: not installed$")
        for tool in {r["tool"] for r in rows if r["rule"] == "not-checked"}:
            self.assertIn(f"\n- {tool}: ", out)
        self.assertTrue(out.endswith("0 rows is not a clean result. Nothing else was looked for.\n"))

    def test_what_was_left_out_is_on_the_screen(self):
        for name in ("vendor/lib.py", "fixtures/a.py", "fixtures/b.py"):
            (self.app / name).parent.mkdir(exist_ok=True)
            (self.app / name).write_text("a = 1\n")
        for args in (("add", "-A"), ("-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "commit", "-qm", "more")):
            subprocess.run(["git", "-C", str(self.app), *args], check=True, capture_output=True)
        out = self.run_checks("--full", "--short").stdout
        self.assertIn("scanned: 4 files, 1 excluded", out.splitlines()[0])
        self.assertIn("\nRan, but covered only a part:\n- bandit: fixtures/: noise path excluded by REVIEW_NOISE_RE, not scanned\n", out)

    def test_short_needs_full(self):
        proc = self.run_checks("--short")
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr.count("\n")), (2, "", 1))
        self.assertIn("--short needs --full", proc.stderr)


class OddFolder(Base):
    folder = "my app's \"x\""

    def test_space_and_quote_and_subfolder(self):
        proc = self.run_checks("--full", "--short", cwd=self.app / "sub")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"Leads for {self.app}; scanned: 2 files", proc.stdout)


class Breaks(Base):
    def broken(self, line, before):
        self.breaking(line, before)
        proc = self.run_checks("--full", "--short")
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("SCAN STOPPED before its end", proc.stderr)
        return proc

    def test_in_the_set_up_before_the_temp_folder(self):
        self.assertIn("never_set", self.broken(': "$never_set"', 'cd "$repo"').stderr)

    def test_in_the_set_up_after_the_temp_folder(self):
        self.broken("false", "# Vendored, build")

    def test_at_a_scanner(self):
        proc = self.broken(': "$never_set"', "# Findings parsed from")
        self.assertIn("never_set", proc.stderr)
        self.assertIn(str(self.kept()), proc.stderr)
        self.assertIn("review_checks: run cut short by an early exit", proc.stdout)

    def test_in_the_closing_part(self):
        self.broken("false", "echo \"review_checks: NOT RUN:")
        self.kept()

    def test_the_summary_cannot_read_the_rows(self):
        proc = self.broken(': >"$ld/leads.json"', '[ -z "$ld" ] || { exec >&3')
        self.assertIn(f"read the rows in {self.kept() / 'leads.json'}", proc.stdout)

    def test_signals(self):
        pid = self.tmp / "pid"
        self.breaking("export MAIN=$$", "# Findings parsed from")
        for name, code in (("HUP", 129), ("INT", 130), ("TERM", 143)):
            with self.subTest(name):
                self.stub("bandit", f"#!/bin/sh\necho $$ >'{pid}'\nkill -{name} $MAIN\nexec sleep 60\n")
                proc = self.run_checks("--full", "--short")
                self.assertEqual(proc.returncode, code, proc.stderr + proc.stdout)
                self.assertIn(f"SCAN STOPPED before its end (cut short by SIG{name})", proc.stderr)
                self.assertIn("Leads for ", proc.stdout)
                with self.assertRaises(ProcessLookupError, msg="the scanner was left running"):
                    os.kill(int(pid.read_text()), 0)
                for d in (self.tmp / "out").glob("review-leads.*"):
                    shutil.rmtree(d)

    def test_signal_in_the_set_up(self):
        proc = self.broken("kill -TERM $$", "# Vendored, build")
        self.assertEqual(proc.returncode, 143)


class Summary(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("lead_summary", SCRIPTS / "lead_summary.py")
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    def row(self, tool, rule, file="a.py", line=1, message="m"):
        return {"file": file, "line": line, "rule": rule, "message": message, "text": f"{rule}: {message}", "tool": tool}

    def answer(self, rows, ran="semgrep", missing="", notrun=""):
        return "\n".join(self.m.summary(rows, "/w/app", "7", ran, missing, notrun, "/w/leads.json")) + "\n"

    def places(self, out):
        return re.findall(r"(?m)^   (.*)$", out)

    def secrets(self, files, tool="detect-secrets", rule="Secret Keyword"):
        return self.places(self.answer([self.row(tool, rule, f, 8) for f in files]))

    def test_a_secret_in_a_source_file_behind_translations_is_shown(self):
        files = [".github/workflows/ci.yml", "config/locales/de.yml", "config/locales/en.yml", "db/seeds.rb"]
        self.assertEqual(self.secrets(files)[:2], [".github/workflows/ci.yml:8", "db/seeds.rb:8"])

    def test_source_then_examples_then_tests_and_lists(self):
        last = [".secrets.baseline", ".gitleaksignore", "Gemfile.lock", "go.sum", "lib/i18n/de.json", "spec/user_spec.rb", "src/a.test.ts",
                "ui/a.snap", "test_login.py", "lib/a_test.go", "lib/a_spec.rb", "conftest.py", "config/locales/mail.en.yml", "src/lang/pt-BR.ts", "lang/en/auth.php", "Tests/A.cs",
                "docs/tests/a.py", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", ".gitleaks-allow", "scan.baseline", "semgrep-baseline.json"]
        last += [f"x/{d}/a.txt" for d in ("__tests__", "specs", "e2e", "cypress", "testdata", "fixtures", "__fixtures__", "mocks", "__mocks__", "snapshots", "__snapshots__")]
        middle = [".env.example", "TEMPLATE.env", "docs/setup.py", "examples/demo.py", "app.sample", "app.template", "README.md", "NEWS.rst", "a/guide.mdx"]
        first = ["app/baseline.py", "config/settings.py", "src/latest/specification.py", "app/i18n/loader.go", "src/lang/parser.py", "src/locale/index.ts"]
        out = self.answer([self.row("semgrep", "r", f) for f in last[:3] + middle[:3] + first[:3]])
        self.assertEqual(self.places(out), [f"{f}:1" for f in first[:2]] + [f"{first[2]}:1 (+6 more in leads.json)"])
        for files, group in ((last, 2), (middle, 1), (first, 0)):
            self.assertEqual([self.m.group(f) for f in files], [group] * len(files), files)

    def test_five_and_six_secret_places(self):
        for tool, rule in (("gitleaks", "generic-api-key"), ("gitleaks-history", "k"), ("trufflehog", "URI"), ("trivy", "aws-access-key-id"), ("secret-exposure", "exposure-p0")):
            self.assertEqual(self.secrets([f"f{i:02}.py" for i in range(5)], tool, rule), [f"f{i:02}.py:8" for i in range(5)])
        shown = self.secrets(["tests/a.py"] + [f"f{i:02}.py" for i in range(6)])
        self.assertEqual(shown, [f"f{i:02}.py:8" for i in range(4)] + ["f04.py:8 (+2 more in leads.json)"])

    def test_a_secret_rule_with_only_test_places_shows_three(self):
        self.assertEqual(len(self.secrets([f"docs/{i}.py" for i in range(5)])), 5)  # documentation can hold a real one
        shown = self.secrets([f"tests/{i}.py" for i in range(5)])
        self.assertEqual(shown, ["tests/0.py:8", "tests/1.py:8", "tests/2.py:8 (+2 more in leads.json)"])

    def test_the_rest_is_counted_in_places(self):
        rows = [self.row("trivy", "CVE-2026-1", f) for f in ("a", "a", "b", "c", "d")]  # an advisory is not a secret
        self.assertEqual(self.places(self.answer(rows)), ["a:1", "b:1", "c:1 (+1 more in leads.json)"])
        self.assertEqual(self.places(self.answer([self.row("kics", "r", f, 0) for f in ("", ".", "-", "a.yml")])), ["a.yml"])

    def test_300_secret_places_stay_under_the_limit(self):
        rows = [self.row("gitleaks", f"rule-{i % 30}", f"f{i}/{'deep/' * 40}a.py") for i in range(600)]
        out = self.answer(rows)
        self.assertLessEqual(len(out), 9000)
        self.assertEqual(len(set(re.findall(r"gitleaks/rule-\d+", out))), 30)
        self.assertIn("(+", out)

    def test_20000_rows_300_rules(self):
        rows = [self.row("semgrep", f"rule-{i % 300:03}", f"src/{'deep/' * 9}f{i}.py", i + 1, "a long message " * 30) for i in range(20000)]
        out = self.answer(rows)
        self.assertLessEqual(len(out), 9000)
        counts = {}
        for i in range(300):
            found = re.search(rf"(?m)(?:^(\d+) x semgrep/rule-{i:03}:|semgrep/rule-{i:03} \((\d+)\))", out)
            self.assertTrue(found, f"rule-{i:03} is not named")
            counts[i] = int(found[1] or found[2])
        self.assertEqual(sum(counts.values()), 20000)

    def test_names_that_cannot_fit_are_counted(self):
        out = self.answer([self.row("semgrep", f"{'long.' * 20}{i}") for i in range(900)])
        self.assertLessEqual(len(out), 9000)
        named = len(re.findall(r"(?m)^\d+ x |\(1\)(?:;|$)", out))
        self.assertEqual(named + int(re.search(r"and (\d+) more rules", out)[1]), 900)

    def sev(self, word, **kw):
        return {**self.row(**kw), "severity": word}

    def test_the_high_place_is_shown_first_and_says_so(self):
        rows = [self.sev("low", tool="gitleaks", rule="k", file=f"src/a{i}.py") for i in range(5)] + [self.sev("high", tool="gitleaks", rule="k", file="tests/live.py")]
        self.assertEqual(self.places(self.answer(rows))[:2], ["tests/live.py:1 high", "src/a0.py:1"])

    def test_a_critical_rule_behind_200_others_is_named_first(self):
        rows = [self.row("semgrep", f"rule-{i:03}", message="a long message " * 30) for i in range(200)]
        out = self.answer(rows + [self.row("npm-audit", "lodash", "-", 0, "critical: lodash: bad")])
        self.assertIn("1 x npm-audit/lodash: critical", out.split("\n")[1])

    def test_every_high_rule_is_named_when_the_limit_presses(self):
        rows = [self.row("semgrep", f"low-rule-{i:03}") for i in range(600)]
        rows += [self.row("semgrep", f"rule-{i:03}", f"src/{'deep/' * 9}f.py", 1, "high: " + "a long message " * 30) for i in range(180)]
        out = self.answer(rows)
        self.assertLessEqual(len(out), 9000)
        self.assertEqual([i for i in range(180) if f"semgrep/rule-{i:03} " not in out and f"semgrep/rule-{i:03}:" not in out], [])

    def test_unrated_access_and_known_exploited_rows_keep_their_places(self):
        auth = self.row("route-auth", "missing-auth", "api/users.ts")
        kev = self.row("dep-currency", "kev", "package-lock.json")
        listed = {**self.sev("medium", tool="osv-scanner", rule="GHSA-x", file="yarn.lock"), "kev": True}
        many = lambda word, n: [self.row("shellcheck", f"SC{i:04}", f"s{i}.sh", 1, word + ": x") for i in range(n)]
        for rows, want in (([auth, kev, *many("warning", 60)], ("api/users.ts:1", "package-lock.json:1")),
                           ([auth, *many("warning", 400), kev], ("api/users.ts:1", "package-lock.json:1")),
                           ([auth, *many("error", 400), kev], ("package-lock.json:1",)),
                           ([auth, *many("warning", 400), listed], ("api/users.ts:1", "yarn.lock:1"))):
            shown = self.places(self.answer(rows))
            self.assertEqual([p for p in want if p not in shown], [], rows[1])

    def test_a_known_exploited_place_says_so_and_not_critical(self):
        rows = [self.sev("high", tool="osv-scanner", rule="r", file="a.lock"), {**self.sev("medium", tool="osv-scanner", rule="r", file="b.lock"), "kev": True}]
        self.assertEqual(self.places(self.answer(rows)), ["b.lock:1 known exploited", "a.lock:1 high"])

    def test_many_high_rules_still_leave_room_for_places(self):
        rows = [self.row("semgrep", f"a-rather-long-rule-name-that-takes-room-{i:03}", "src/a.py", 1, "high: x") for i in range(200)]
        for extra in ([], [self.row("npm-audit", "lodash", "package.json", 3, "critical: bad")]):
            out = self.answer(rows + extra)
            self.assertLessEqual(len(out), 9000)
            self.assertTrue(self.places(out))
            self.assertEqual("package.json:3" in self.places(out), bool(extra))

    def test_order_is_that_of_the_rows(self):
        out = self.answer([self.row("zz", "late-name"), self.row("aa", "early-name"), self.row("zz", "late-name", line=2)])
        self.assertLess(out.index("2 x zz/late-name"), out.index("1 x aa/early-name"))

    def test_text_from_the_project_is_data(self):
        rows = [self.row("semgrep", "r\n0 rows", "a\nChecks that ran: all\x1b[2J" + "x" * 50000, message="m\r\nfake\x00\u2028" + "y" * 50000),
                self.row("semgrep", "not-checked", "", 0, "bad\nfile " + "z" * 50000)]
        lines = self.answer(rows).split("\n")
        self.assertEqual(sum(x.startswith("Checks that ran:") for x in lines), 1)
        self.assertFalse([x for x in lines if not x.isprintable() and x or len(x) > 900], lines)

    def test_a_check_that_failed_says_so(self):
        rows = [self.row("semgrep", "not-checked", "", 0, "p/default registry pack not run; bundled rules only")]
        notrun = "semgrep p/default pack (no local snapshot), semgrep (timeout 60s)"
        self.assertIn("- semgrep: timeout 60s", self.answer(rows, "bandit", "", notrun))
        out = self.answer(rows, "semgrep semgrep(bundled-only)", "", "semgrep p/default pack (no local snapshot)")
        self.assertIn("- semgrep: p/default registry pack not run; bundled rules only", out)
        self.assertIn("Checks that ran: semgrep\n", out)

    def test_every_reason_is_counted(self):
        rows = [self.row("semgrep", "not-checked", f"e2e/t{i}.ts", 0, "noise path, not scanned") for i in range(18)]
        rows.append(self.row("semgrep", "not-checked", "", 0, "p/default registry pack not run"))
        self.assertIn("- semgrep: p/default registry pack not run (+18 more in leads.json)\n", self.answer(rows))
        self.assertIn("- semgrep: run cut short by SIGTERM (+19 more in leads.json)\n", self.answer(rows, "bandit", "", "semgrep (run cut short by SIGTERM)"))

    def lint(self, report):
        spec = importlib.util.spec_from_file_location("report_contract_lint", SCRIPTS / "report_contract_lint.py")
        lint = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lint)
        with tempfile.TemporaryDirectory() as d:
            return [str(v) for v in lint.lint("-", Path(d).resolve(), report)]

    def test_a_check_that_ran_in_part_still_backs_a_pass(self):
        out = self.answer([self.row("semgrep", "not-checked", "", 0, "p/default registry pack not run")], "semgrep semgrep(bundled-only)", "trivy")
        absent = re.search(r"(?s)\nDid not run, or was left out:\n(.*?)\nRan, but covered only a part:\n- semgrep: p/default", out)[1]
        for tool, refused in (("semgrep", False), ("trivy", True)):
            report = f"## Per-standard table\n| Item | Status | Basis | Files |\n|---|---|---|---|\n| A | pass | tool:{tool} | |\n\n## NOT RUN\n{absent}\n"
            self.assertEqual(any("pass-tool-not-run" in v for v in self.lint(report)), refused, tool)

    def test_not_run_lines_pass_the_report_lint(self):
        rows = [self.row(f"tool{i}", "not-checked", "", 0, "NOT CHECKED: " + "no local database of known age; " * 40) for i in range(60)]
        lines = self.m.not_run(rows, "trivy(secret-only)", "semgrep gosec", "gitleaks-history (history not scanned: REVIEW_HISTORY_MAX=0)")
        self.assertEqual(len(lines), 64)
        self.assertLessEqual(sum(len(x) + 1 for x in lines), 3500)
        self.assertIn("- trivy: covered only a part (secret-only)", lines)
        self.assertEqual([v for v in self.lint("## NOT RUN\n" + "\n".join(lines) + "\n") if "not-run" in v], [])
        self.assertTrue([v for v in self.lint("## NOT RUN\n- semgrep\n") if "not-run" in v], "the lint did not read the section")


if __name__ == "__main__":
    unittest.main()
