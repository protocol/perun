#!/usr/bin/env python3
"""Tests: what `review_checks.sh --only NAME` says about the check it was asked for and the ones it left out (offline).

Scanners are replaced by stubs on a private PATH and the home folder is empty, so the result does not depend on what this computer has installed.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUB = str(ROOT / ".claude/skills/deep-code-review/scripts/review_checks.sh")
STUBS = ("gitleaks", "trufflehog", "semgrep", "osv-scanner", "trivy")  # installed, answering nothing


class Only(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.repo, self.bin = Path(d.name, "repo"), Path(d.name, "bin")
        self.repo.mkdir()
        self.bin.mkdir()
        for name in STUBS:
            (self.bin / name).write_text("#!/bin/sh\nexit 0\n")
            (self.bin / name).chmod(0o755)
        for folder in os.environ["PATH"].split(os.pathsep):  # everything else, except shellcheck
            for f in Path(folder).iterdir() if os.path.isdir(folder) else ():
                link = self.bin / f.name
                if f.name != "shellcheck" and not link.is_symlink() and not link.exists():
                    link.symlink_to(f)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)

    def commit(self, **files):
        for name, text in files.items():
            (self.repo / name).write_text(text)
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "x"], check=True)

    def only(self, name):
        p = subprocess.run(["bash", HUB, "--repo", str(self.repo), "--full", "--only", name], capture_output=True, text=True,
                           env=dict(os.environ, PATH=str(self.bin), HOME=str(self.repo.parent), REVIEW_OFFLINE="1"), timeout=300)
        return json.loads(p.stdout), p.stderr

    def scope(self, name):
        return " ".join(x["message"] for x in self.only(name)[0] if x["tool"] == "review-scope")

    def test_built_in_check_without_a_finding_counts_as_run(self):
        self.commit(Dockerfile="FROM ubuntu:24.04\n")
        rows, err = self.only("dockerfile-chmod")
        self.assertNotIn("no check of that name ran", json.dumps(rows))
        self.assertRegex(err, r"analyzers ran: [^;]*dockerfile-chmod")

    def test_built_in_check_without_its_file_did_not_run(self):
        self.commit(**{"a.py": "x = 1\n"})
        self.assertIn("no check of that name ran", self.scope("dockerfile-chmod"))

    def test_recheck_says_gone_for_a_repaired_dockerfile(self):
        self.commit(Dockerfile="FROM ubuntu:24.04\nRUN chmod 777 /app\n")
        report = self.repo.parent / "report.json"
        report.write_text(json.dumps(self.only("dockerfile-chmod")[0]))
        self.commit(Dockerfile="FROM ubuntu:24.04\n")
        p = subprocess.run(["python3", str(Path(HUB).with_name("audit_sweep.py")), "--recheck", str(report), "--local", str(self.repo)],
                           capture_output=True, text=True, env=dict(os.environ, PATH=str(self.bin), HOME=str(self.repo.parent), REVIEW_OFFLINE="1"), timeout=300)
        self.assertIn("0 now: gone", p.stdout, p.stderr)

    def test_scanner_that_is_not_installed_is_named_in_the_table(self):
        self.commit(**{"a.sh": "#!/bin/sh\necho hi\n"})
        self.assertIn("--only shellcheck: shellcheck is not installed", self.scope("shellcheck"))

    def test_check_whose_program_has_another_name_or_a_stand_in(self):
        self.commit(**{"a.js": "var a = 1;\n", "a.py": "x = 1\n", "go.mod": "module x\n", "a.go": "package x\n"})
        for check, program in (("go-vet", "go"), ("node-check", "node"), ("ruff", "ruff")):
            (self.bin / program).unlink(missing_ok=True)
            self.assertIn(f"--only {check}: {program} is not installed", self.scope(check))

    def test_left_out_scanners_get_no_row(self):
        self.commit(**{"a.py": "x = 1\n", "a.json": "{}\n", "a.sh": "#!/bin/sh\necho hi\n"})
        rows, err = self.only("jq")
        self.assertEqual([x for x in rows if x["tool"] in STUBS], [])
        for name in STUBS:
            self.assertNotIn(f"not run: {name} ", err)

    def test_chosen_scanner_still_gets_its_row(self):
        self.commit(**{"a.py": "x = 1\n"})
        self.assertIn("semgrep", [x["tool"] for x in self.only("semgrep")[0] if x["rule"] == "not-checked"])


if __name__ == "__main__":
    unittest.main()
