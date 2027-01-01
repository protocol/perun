#!/usr/bin/env python3
"""Tests for request data reaching an XPath expression in the bundled semgrep rules (templates/semgrep-taint/py.yml):
perun.py.xpath-injection, with the cleaners that end the flow.

A `# ruleid: <rule>` comment marks the NEXT line as a required finding; every other line must stay clean. Needs semgrep, prints SKIP
without it. All names are fictional. Plain asserts."""
# semgrep-live-test
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.environ.get("RULES") or os.path.join(ROOT, ".claude", "skills", "deep-code-review", "templates", "semgrep-taint")

PY = '''
import xml.etree.ElementTree as ET
import lxml.etree
from flask import request, abort

TITLES = {"a": "title"}

def xpath_lxml(doc):
    # ruleid: xpath-injection
    return doc.xpath("//item[@id='" + request.args["id"] + "']")

def xpath_compiled():
    # ruleid: xpath-injection
    return lxml.etree.XPath(f"//item[@id='{request.query_string.decode()}']")

def xpath_etree(p):
    tree = ET.parse(p).getroot()
    # ruleid: xpath-injection
    return tree.findall(".//item[@id='" + request.args["id"] + "']")

def xpath_variable(doc):
    return doc.xpath("//item[@id=$i]", i=request.args["id"])

def xpath_table(doc):
    return doc.xpath("//" + TITLES.get(request.args["k"]))

def xpath_quote_refused(doc):
    v = request.args["id"]
    if "'" in v:
        abort(400)
    return doc.xpath(f"//item[@id='{v}']")

def xpath_quote_replaced(doc):
    return doc.xpath("//item[@id='" + request.args["id"].replace("'", "&apos;") + "']")

def not_a_document(pattern):
    return pattern.findall(request.args["text"])
'''

if not shutil.which("semgrep"):
    if os.environ.get("REQUIRE_SEMGREP") == "1":
        sys.exit("FAIL: REQUIRE_SEMGREP=1 but semgrep is not installed")
    print("SKIP: semgrep not installed")
    sys.exit(0)
NAMES = ("xpath-injection",)
want = {(i + 2, m.group(1)) for i, line in enumerate(PY.splitlines()) if (m := re.match(r"\s*# ruleid: (\S+)$", line))}
with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, "app.py"), "w") as f:
        f.write(PY)
    run = subprocess.run(["semgrep", "--config", RULES, "--jobs", "2", "--metrics=off", "--disable-version-check", "--json", "--quiet", "--", "app.py"],
                         capture_output=True, text=True, env=dict(os.environ, HOME=d, SEMGREP_USER_HOME=d), cwd=d)
    r = json.loads(run.stdout)
assert not r["errors"], r["errors"]
got = {(x["start"]["line"], x["check_id"].rsplit(".", 1)[-1]) for x in r["results"] if x["check_id"].rsplit(".", 1)[-1] in NAMES}
assert got == want, ("unexpected", sorted(got - want), "missed", sorted(want - got))
print(f"semgrep-py-reqsinks: ok ({len(want)} findings, no others)")
