#!/usr/bin/env python3
"""Secret rating: a `Secret Keyword` word in a translation data file is low, an unquoted name with no digit in source code is not high,
the short answer counts high, medium and low, and audit_sweep.py reads single secret rows so a new key never hides in a summary row.

Stand-in scanners on a hermetic PATH. Every value is made up and built from pieces. Run: python3 scripts/test_secret_rating.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_secret_row_severity import SYS, hub, tok

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(SCRIPTS))
import lead_summary  # noqa: E402

V = tok("v", 14) + "7q"  # letters and digits
W = "Kp" + "Lmzq" + "RtVw" + "Ynbc"  # mixed-case letters only
NAME = "userSecret" + "FromVault"  # an identifier with no digit
PW = "pass" + "word"
LOW = {  # file -> its line 1
    "locales/en.json": f'"{PW}": "New {PW}"',
    "i18n/de.properties": f"{PW}.reset=Passwort zuruecksetzen",
}
NOT_LOW = {
    "locales/fr.json": f'"{PW}": "{V}"',
    "locales/es.json": f'"{PW}": "{W}"',
    "translation/production.yaml": f"{PW}: {V}  # set by hand",
    "lang/block.yaml": f"{PW}: |\n  {V}",
    "locales/min.json": f'"{PW}": "New {PW}", "x": "' + "y " * 2100 + '"',
    "locales/en.py": f'{PW} = "New {PW}"',
}
HIGH = {
    "locales/gh.json": '"token": "' + "gh" + "p_" + tok("gh", 36) + '"',
    "quoted.py": f'{PW.upper()} = "{V}"',
    "quoted_name.py": f'{PW} = "{NAME}"',
    "template.js": f"const {PW} = `{NAME}`;",
    "digit.go": f"{PW}: {V},",
    "dsn.go": f'dsn := "host=db {PW}={V} sslmode=disable"',
    "envlist.py": f'env = ["PGPASSWORD={V}"]',
    "unquoted.env": f"DB_{PW.upper()}={NAME}",
    "unquoted.sh": f"DB_{PW.upper()}={NAME}",
}
MEDIUM = {
    "name.go": f"{PW}: {NAME},",
    "heredoc.rb": f"  export DB_{PW.upper()}={NAME}",
}
SWEEP_GITLEAKS = """#!/usr/bin/env python3
import json, sys
a = sys.argv[1:]
if "-r" in a:
    found = []
    if "--no-git" in a:
        for i, line in enumerate(open("src/keys.py").read().splitlines(), 1):
            found.append({"RuleID": "generic-api-key", "Description": "d", "File": "src/keys.py", "StartLine": i, "Fingerprint": str(i), "Secret": "x", "Match": "x"})
    open(a[a.index("-r") + 1], "w").write(json.dumps(found))
"""


class Rating(unittest.TestCase):
    def test_ratings(self):
        files = {f: c + "\n" for f, c in {**LOW, **NOT_LOW, **HIGH, **MEDIUM}.items()}
        rows, out, _ = hub(files)
        got = {f: rows[("detect-secrets", f)]["severity"] for f in files}
        self.assertEqual({f: got[f] for f in LOW}, dict.fromkeys(LOW, "low"), out[-300:])
        self.assertEqual({f: s for f, s in got.items() if f in NOT_LOW and s == "low"}, {})
        self.assertEqual({f: got[f] for f in HIGH}, dict.fromkeys(HIGH, "high"))
        self.assertEqual({f: got[f] for f in MEDIUM}, dict.fromkeys(MEDIUM, "medium"))

    def test_short_answer_counts_ratings(self):
        rows = [{"tool": "detect-secrets", "rule": "Secret Keyword", "file": f"f{i}.py", "line": 1, "message": "m", "severity": s}
                for i, s in enumerate(["high"] * 2 + ["medium"] * 3 + ["low"] * 9)]
        text = "\n".join(lead_summary.summary(rows, "app", "n files", "detect-secrets", "", "", "leads.json"))
        self.assertIn("more in leads.json: 2 high, 3 medium, 9 low in all)", text)


class Sweep(unittest.TestCase):
    def test_new_key_after_rewritten_history_is_reported(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t).resolve()
            for d in ("repo/src", "bin", "tmp"):
                (t / d).mkdir(parents=True)
            for b in SYS:
                if p := shutil.which(b):
                    (t / "bin" / b).symlink_to(p)
            (t / "bin/gitleaks").write_text(SWEEP_GITLEAKS)
            (t / "bin/gitleaks").chmod(0o755)
            env = {"PATH": f"{t}/bin", "HOME": str(t), "PERUN_HEAVY_DIR": str(t / "heavy"), "DCR_CACHE_ROOT": str(t / "nocache"), "DCR_USER_BIN": "", "TMPDIR": str(t / "tmp")}
            g = lambda *a: subprocess.run(["git", "-C", str(t / "repo"), "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", *a], check=True, capture_output=True, timeout=60)
            keys = [f'k{i} = "{tok(str(i))}"' for i in range(5)]

            def sweep(**extra):
                r = subprocess.run([sys.executable, str(SCRIPTS / "audit_sweep.py"), "--state", str(t / "s.json"), "--local", str(t / "repo")],
                                   capture_output=True, text=True, env={**env, **extra}, timeout=300)
                return [x for x in (line.split("\t") for line in r.stdout.splitlines()[1:]) if len(x) > 4 and x[4] == "gitleaks"]

            g("init", "-q")
            (t / "repo/src/keys.py").write_text("\n".join(keys[:4]) + "\n")
            g("add", "-A"), g("commit", "-qm", "a")
            self.assertTrue(sweep(REVIEW_FIXTURE_ROWS="0"))  # the state an older version left: one folded row
            (t / "repo/src/keys.py").write_text("\n".join(keys) + "\n")
            g("add", "-A"), g("commit", "-q", "--amend", "-m", "b")
            new = sweep()
            self.assertIn("generic-api-key", [x[3] for x in new])
            self.assertEqual(sweep(), [], "a second sweep reports the same rows again")


if __name__ == "__main__":
    unittest.main()
