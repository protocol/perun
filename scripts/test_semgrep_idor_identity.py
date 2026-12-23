#!/usr/bin/env python3
"""Tests for the identity exclusion of perun.{js,py}.idor-no-identity (templates/semgrep-taint/authz-limits.yml). The exclusion
spells out every identity name, because one metavariable with a regex tried every expression of every function and made the rules
time out on large files. So each name gets its own handler here: reading it clears the handler, and naming it only in a comment or a
string does not. The offline pin keeps the slow form out. RULES=<dir> checks another copy of the rules. The live check needs semgrep:
it prints SKIP and exits 0 without it, unless REQUIRE_SEMGREP=1, which fails instead. All names are fictional. Plain asserts."""
# semgrep-live-test
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.environ.get("RULES") or os.path.join(ROOT, ".claude", "skills", "deep-code-review", "templates", "semgrep-taint")
CONFIG = os.path.join(RULES, "authz-limits.yml")

JS = [f"{a}.{b}" for a in ("req", "request", "ctx") for b in ("user", "session", "auth", "userId", "account", "principal", "currentUser")]
JS += ["res.locals.user", "res.locals.userId", "res.locals.auth"]
JS += [f + "()" for f in ("getSession", "getServerSession", "currentUser", "getCurrentUser", "requireUser", "requireAuth", "getAuth", "auth")]
PY = ["current_user", "request.user", "g.user", "g.current_user", "get_jwt_identity()", "get_jwt()", "get_current_user(request)", 'session["uid"]']

# (file name, source, line numbers that must report)
js = "".join(f"async function ok{i}(req, res) {{\n  const who = {n};\n  res.json(await Doc.findById(req.params.id));\n}}\n" for i, n in enumerate(JS))
py = "".join(f"def ok{i}(request, pk):\n    who = {n}\n    return Doc.objects.get(pk=pk)\n" for i, n in enumerate(PY))
js_bad = 'async function bad(req, res) {\n  // req.user is not read\n  log("getSession()");\n  res.json(await Doc.findById(req.params.id));\n}\n'
py_bad = 'def bad(request, pk):\n    # current_user is not read\n    log("request.user")\n    return Doc.objects.get(pk=pk)\n'
FILES = {"a.js": js + js_bad, "a.py": py + py_bad}
WANT = {"a.js": [js.count("\n") + 4], "a.py": [py.count("\n") + 4]}

# Offline pin: no identity exclusion binds a bare metavariable to every expression.
for rule in re.split(r"(?m)^(?=- id: )", open(CONFIG).read()):
    if rule.split("\n", 1)[0].endswith(".idor-no-identity"):
        assert not re.search(r"<\.\.\. \$[A-Z_]+ \.\.\.>", rule), ("slow pattern is back", rule.split("\n", 1)[0])

if shutil.which("semgrep"):
    with tempfile.TemporaryDirectory() as d:
        for n, b in FILES.items():
            open(os.path.join(d, n), "w").write(b)
        env = dict(os.environ, HOME=d, SEMGREP_USER_HOME=d)
        run = subprocess.run(["semgrep", "--config", CONFIG, "--metrics=off", "--disable-version-check", "--json", "--quiet", "--"] + list(FILES),
                             capture_output=True, text=True, env=env, cwd=d)
        r = json.loads(run.stdout)
    assert not r["errors"], r["errors"]
    got = {n: sorted(x["start"]["line"] for x in r["results"] if x["path"] == n and x["check_id"].endswith("idor-no-identity")) for n in FILES}
    assert got == WANT, ("got", got, "want", WANT)
    print("semgrep-idor-identity: live ok")
elif os.environ.get("REQUIRE_SEMGREP") == "1":
    sys.exit("FAIL: semgrep not installed but REQUIRE_SEMGREP=1, so the live check cannot be skipped")
else:
    print("SKIP: semgrep not installed (offline pins only)")
print("semgrep-idor-identity: ok")
