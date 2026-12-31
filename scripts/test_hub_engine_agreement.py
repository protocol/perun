#!/usr/bin/env python3
"""Tool hub agreement counts engines, not tool names (#2460). njsscan and CodeQL rows carry the CWE numbers their own output
gives, and njsscan never agrees with semgrep because it runs semgrep's engine. Stand-in scanners; no network."""
import json
import os
import subprocess
import unittest

from test_short_answer import Base


def printer(doc):
    return f"#!/bin/sh\ncat <<'END'\n{json.dumps(doc)}\nEND\n"


def semgrep(*files):
    return printer({"results": [{"path": f, "start": {"line": 3}, "check_id": "x.rule", "extra": {"message": "m", "severity": "ERROR", "metadata": {"cwe": "CWE-79: x"}}} for f in files], "errors": [], "paths": {"scanned": list(files)}})


def njsscan(*hits):
    return printer({"nodejs": {rule: {"metadata": {"severity": "ERROR", "description": "d", **({"cwe": cwe} if cwe else {})}, "files": [{"file_path": f, "match_lines": [3, 3]}]} for rule, f, cwe in hits}, "templates": {}, "errors": []}) + "exit 1\n"


def codeql(*hits):
    rules = [{"id": rule, "properties": {"tags": ["security", *tags]}} for rule, _, tags in hits]
    results = [{"ruleId": rule, "message": {"text": "m"}, "locations": [{"physicalLocation": {"artifactLocation": {"uri": f}, "region": {"startLine": 4}}}]} for rule, f, _ in hits]
    sarif = json.dumps({"runs": [{"tool": {"driver": {"name": "CodeQL", "rules": []}, "extensions": [{"rules": rules}]}, "results": results}]})
    return f"""#!/bin/sh
[ "$2" = analyze ] || exit 0
for a; do case $a in --output=*) cat >"${{a#--output=}}" <<'END'
{sarif}
END
esac; done
"""


ESLINT = printer([{"filePath": "a.js", "messages": [{"ruleId": "security/detect-eval-with-expression", "line": 3, "message": "eval"}]}])


class Engines(Base):
    def rows(self, row_key=False):
        for name in "abcde":
            (self.app / f"{name}.js").write_text("x\n" * 9)
        (self.app / "eslint.config.js").write_text("// security\n")
        (self.app / "node_modules/.bin").mkdir(parents=True, exist_ok=True)
        eslint = self.app / "node_modules/.bin/eslint"
        eslint.write_text(ESLINT)
        eslint.chmod(0o755)
        self.stub("semgrep", semgrep("b.js", "c.js", "d.js"))
        self.stub("njsscan", njsscan(("eval_nodejs", "a.js", "CWE-95: x"), ("xss", "b.js", "cwe-79"), ("no_number", "e.js", None)))
        self.stub("codeql", codeql(("js/xss", "c.js", ["external/cwe/cwe-079", "external/cwe/cwe-116"]), ("js/plain", "d.js", []),
                                   ("js/second", "e.js", ["external/cwe/cwe-116"])))
        subprocess.run(["git", "-C", str(self.app), "add", "--", "*.js"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.app), "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "commit", "-qm", "js"], check=True, capture_output=True)  # the hub reads committed files
        run = self.script
        self.script = self.tmp / "wrap.sh"
        self.script.write_text(f'export REVIEW_CODEQL=1 REVIEW_TEST_CMD=true{" REVIEW_ROW_KEY=1" if row_key else ""}\nexec /bin/bash "{run}" "$@"\n')
        proc = self.run_checks("--full")
        self.script = run
        return {(r["tool"], r["file"]): r for r in json.loads(proc.stdout) if r["file"].endswith(".js") and r["rule"] != "not-checked"}

    def test_agreement_needs_two_engines_and_a_number_from_the_tool(self):
        got = self.rows()
        self.assertEqual({k for k, r in got.items() if r.get("tier")}, {("semgrep", "c.js"), ("codeql", "c.js")}, got)
        self.assertIn(" [CWE-95]", got["njsscan", "a.js"]["message"])
        self.assertIn(" [CWE-79] [CWE-116]", got["codeql", "c.js"]["message"])
        # one engine, same line: no agreement mark of either kind
        self.assertNotIn("corroborated", got["semgrep", "b.js"]["message"] + got["njsscan", "b.js"]["message"])
        # eslint gives no number, and no rule here gets a made-up one
        for key in (("eslint-security", "a.js"), ("codeql", "d.js"), ("njsscan", "e.js")):
            self.assertNotIn("[CWE-", got[key]["message"], key)

    def test_repeat_audit_text_is_unchanged(self):
        got = self.rows(row_key=True)
        self.assertNotIn("[CWE-", got["njsscan", "a.js"]["message"] + got["codeql", "c.js"]["message"])


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    unittest.main(defaultTest=["Engines"])
