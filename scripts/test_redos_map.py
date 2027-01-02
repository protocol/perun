#!/usr/bin/env python3
"""redos_map.py: measured slow regular expressions in JS/TS, and their clean twins. Fictional fixtures."""
import contextlib, io, os, re, shutil, sys, tempfile, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts"))
import audit_sweep  # noqa: E402
import redos_map as R  # noqa: E402

if not shutil.which("node"):
    print("SKIP: no node"); sys.exit(0)


def scan(code):
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "server.js"), "w") as f: f.write(code)
        return R.scan(d)


fail = []
def check(name, ok):
    if not ok: fail.append(name)


for p in ["/^(a+)+$/", "/^(a|a)*$/", "/(.*)*x/", "/(a+)+$/", "/^(\\w+\\s?)*$/", "/a*a*a*b/", "new RegExp('^(a+)+$')"]:
    rows = scan("const r = %s;\n" % p)[0]
    check("slow " + p, len(rows) == 1 and rows[0][2].startswith("redos-") and "lead:" in rows[0][3])
for p in ["/^a+$/", "/^(?=(a+))\\1$/", "/^[a-z]+(\\.[a-z]+)*$/", "/\\s+$/", "/(a|b)*c/", "/^\\d{1,4}$/"]:
    check("clean " + p, scan("const r = %s;\n" % p)[0] == [])
check("comment and string", scan("// /(a+)+$/\nconst s = '/(a+)+$/'; const x = a / b / c;\n")[0] == [])
check("markup is not a literal", scan("const e = <p>(a+)+$</p>;\n")[0] == [])
rows = scan("app.get('/x', (req, res) => {\n  const q = req.query.q;\n  res.send(/^(a+)+$/.test(q));\n});\n")[0]
check("sender named", len(rows) == 1 and rows[0][1] == 3 and "(req.query.q)" in rows[0][3])
rows = scan("const RE = /^(a+)+$/;\nconst m = req.body.name.match(RE);\n")[0]
check("sender through a constant", len(rows) == 1 and "(req.body.name)" in rows[0][3])
check("length bound", scan("const q = req.query.q;\nif (q.length > 20) return;\n/^(a+)+$/.test(q);\n")[0] == [])
check("a large bound does not help", len(scan("const q = req.query.q;\nif (q.length > 5000) return;\n/^(a+)+$/.test(q);\n")[0]) == 1)

start = time.time()
_, _, total, missed, _ = scan("".join("const r%d = /^item%d-[a-z]+(,\\s*\\d+)*$/;\n" % (i, i) for i in range(500)))
check("500 patterns: %d, %d missed, %.1f s" % (total, missed, time.time() - start), total == 500 and not missed and time.time() - start < 10)
start = time.time()
res = R.measure([{"src": "^(a+)+$", "flags": "", "max": 10 ** 9, "attacks": [["", "a"]]}] * 200, budget=1)
check("budget stops a long run", 0 < len(res) < 200 and time.time() - start < 7)

# node starts without NODE_OPTIONS and NODE_PATH: nothing of the caller's shell, or of a scanned project, is loaded into it.
with tempfile.TemporaryDirectory() as d:
    mark, hook = os.path.join(d, "ran"), os.path.join(d, "hook.js")
    with open(hook, "w") as f: f.write('require("fs").writeFileSync(%r, "x");\n' % mark)
    os.environ["NODE_OPTIONS"] = "--require " + hook
    rows = scan("const r = /^(a+)+$/;\n")[0]
    del os.environ["NODE_OPTIONS"]
    check("NODE_OPTIONS not passed on", len(rows) == 1 and not os.path.exists(mark))
check("no second engine", "recheck" not in open(R.__file__).read())

# The own text scan is linear: processor time, so a loaded computer does not decide (node is left out here). Each of the
# first two inputs takes well over the bound when its limit in redos_map.py is gone (open comment, look-back, value search).
real, R.measure = R.measure, lambda jobs, budget=0: {}
for name, code in [("open comment", "/*x\n" * 67500), ("many patterns", "".join("const r = /^a%d+$/; r.test(req.query.q);\n" % i for i in range(6000))),
                   ("open classes", "(/[" * 30000)]:
    start = time.process_time()
    scan(code)
    used = time.process_time() - start
    check("%s: %.1f s" % (name, used), used < 3)
for name, code in [("large file", "// x\n" * 70000), ("long line", "x = 1; " * 800)]:
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "server.js"), "w") as f: f.write(code)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()): R.main(["redos_map.py", d])
        check(name + " is named", "not-checked\t1 file(s) not read for size" in out.getvalue() and "server.js" in out.getvalue())
R.measure = real
R.SCAN_S, was = -1, R.SCAN_S
check("reading has a time limit", scan("const r = /^(a+)+$/;\n")[2:] == (0, 0, ["server.js"]))
R.SCAN_S = was

check("a text node refuses is not a gap", R.measure([{"src": "(+a", "flags": "", "max": 64, "attacks": [["", "a"]]}]) == {0: None})
worker, here = R.WORKER, os.getcwd()
with tempfile.TemporaryDirectory() as d:
    os.chdir(d)
    R.WORKER = 'require("fs").writeSync(1, JSON.stringify([0, process.cwd()]) + "\\n")'
    check("node does not start in the scanned project", R.measure([{}]).get(0) == os.path.abspath(os.sep))
    os.chdir(here)
R.WORKER, start = "for (;;) {}", time.time()
check("a hung node is stopped from outside", R.measure([{}], budget=0) == {} and time.time() - start < 20)
R.WORKER = worker

# A gap this computer or the file itself causes never blocks a sweep.
for msg in ["1 of 1 regular expressions were not measured (no node)", "2 of 9 regular expressions were not measured (time limit)",
            "1 file(s) not read for size or time (over 300 KB, a line over 5,000 characters, or after 30 s; first 3: a.js)"]:
    check("environment gap: " + msg, audit_sweep.env_gap({"tool": "redos", "rule": "not-checked", "file": "-", "line": 0, "message": msg, "text": "not-checked: " + msg}))

# The hub keeps the ReDoS rules of a project's own ESLint setup (the filter is read from review_checks.sh).
hub = open(os.path.join(R.__file__.rsplit(os.sep, 1)[0], "review_checks.sh")).read()
sec = re.compile(re.search(r'SEC = re\.compile\(r"(.*)"\)\n', hub).group(1))
check("eslint filter", sec.match("regexp/no-super-linear-backtracking") and sec.match("regexp/no-super-linear-move") and not sec.match("regexp/strict"))

print("FAIL: " + "; ".join(fail) if fail else "ok")
sys.exit(1 if fail else 0)
