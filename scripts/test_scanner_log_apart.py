"""review_checks.sh reads a scanner's answer from its answer alone, and what it tells in its log from the log. Stub scanners, no network."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

RC = Path(os.environ.get("REVIEW_CHECKS") or Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/review_checks.sh")

# One stub for every scanner. STUBS names, per scanner, the answer ("out"), the log written before and after it ("log"),
# the exit code ("rc"), a wait ("sleep") and the one argument that gets the answer ("only").
STUB = """import json, os, sys, time
n, a = os.path.basename(sys.argv[0]), sys.argv[1:]
n = {"eslint": "eslint-security", "bundle-audit": "bundler-audit"}.get(n, n)
if n == "ruff" and "--select" in a: n = "ruff-security"
if n == "semgrep" and ".semgrep.yml" in a: n = "semgrep-repo"
if n == "trivy" and "secret" in a: n = "trivy-secret"
if n == "guarddog" and "--version" in a: print("guarddog 3.2.0"); sys.exit(0)
if n == "nuclei" and "-tl" in a: print("a.yaml"); print("b.yaml"); sys.exit(0)
if n == "solhint" and a[-1] == "canary.sol": print(json.dumps({"runs": [{"results": [{"ruleId": "avoid-tx-origin"}]}]})); sys.exit(1)
s = json.load(open(os.environ["STUBS"])).get(n, {})
time.sleep(s.get("sleep", 0))
log = s.get("log", "")
if log: print(log, file=sys.stderr, flush=True)
if "only" not in s or any(x.endswith(s["only"]) for x in a):
    if s.get("out"): print(s["out"], flush=True)
if log and "once" not in s: print(log, file=sys.stderr, flush=True)
sys.exit(s.get("rc", 0))
"""
TOOLS = """actionlint ansible-lint bandit brakeman bundle-audit cargo cargo-audit cargo-deny cfn-lint checkov cppcheck curl detect-secrets
devskim flawfinder go govulncheck grype guarddog hadolint kube-linter kube-score licensee mobsfscan njsscan nuclei osv-scanner pmd psalm
rubocop ruff scorecard semgrep sobelow solhint staticcheck tflint tfsec trivy trufflehog zizmor""".split()


def scan(files, stubs, base=None, untracked=None, args=(), env=None, nojoin=False):
    """Review a commit that adds FILES to a repository holding BASE; return the rows and all printed text."""
    with tempfile.TemporaryDirectory(prefix="logapart.") as t:
        t = Path(t).resolve()
        for d in ("bin", "repo", "home/cargo/advisory-db", "home/bundler/gems"):
            (t / d).mkdir(parents=True)
        (t / "stub.py").write_text(f"#!{sys.executable}\n{STUB}")
        (t / "stub.py").chmod(0o755)
        for n in TOOLS:
            (t / "bin" / n).symlink_to(t / "stub.py")
        if nojoin:  # a cat that cannot read the log file
            (t / "bin/cat").write_text('#!/bin/sh\ncase "$1" in */log) exit 1 ;; esac\nexec /bin/cat "$@"\n')
            (t / "bin/cat").chmod(0o755)
        (t / "stubs.json").write_text(json.dumps(stubs))
        e = {"PATH": f"{t / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(t / "home"), "TMPDIR": str(t), "STUBS": str(t / "stubs.json"), "DCR_USER_BIN": "",
             "CARGO_HOME": str(t / "home/cargo"), "BUNDLER_AUDIT_DB": str(t / "home/bundler"), "PERUN_HEAVY_DIR": str(t / "heavy"), "REVIEW_SEMGREP_REGISTRY": "0",
             "HTTP_PROXY": "http://127.0.0.1:0", "HTTPS_PROXY": "http://127.0.0.1:0", **(env or {})}
        repo = t / "repo"
        git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)

        def write(fs):
            for n, s in fs.items():
                (repo / n).parent.mkdir(parents=True, exist_ok=True)
                (repo / n).write_text(s)

        git("init", "-q")
        write(base or {})
        git("add", "-A")
        git("commit", "-q", "--allow-empty", "-m", "base")
        write(files)
        git("add", "-A")
        git("commit", "-q", "-m", "files")
        for n, s in (untracked or {}).items():
            write({n: s})
            (repo / n).chmod(0o755)
            if s == "stub":
                (repo / n).unlink()
                (repo / n).symlink_to(t / "stub.py")
        r = subprocess.run(["bash", str(RC), "--base", "HEAD~1", *args], cwd=repo, env=e, capture_output=True, text=True, timeout=110)
        assert "[" in r.stdout, (r.returncode, r.stdout[-1500:], r.stderr[-2500:])
        return json.loads(r.stdout[r.stdout.index("["):]), r.stdout + r.stderr


FAILED = []


def check(name, ok, detail=""):
    if not ok:
        FAILED.append(name)
        print(f"FAIL - {name}: {str(detail)[:400]}")


def of(rows, tool):
    """The rules of TOOL's findings and the texts of its not-checked rows."""
    mine = [r for r in rows if r["tool"] == tool]
    return [r["rule"] for r in mine if r["rule"] != "not-checked"], [r["message"] for r in mine if r["rule"] == "not-checked"]


J = json.dumps
loc = lambda f: [{"physicalLocation": {"artifactLocation": {"uri": f}, "region": {"startLine": 1}}}]
sarif = lambda rule="", f="x": J({"runs": [{"results": [{"ruleId": rule, "message": {"text": "m"}, "locations": loc(f)}] if rule else []}]})
# a stub whose log holds an empty answer of the same form, before and after the real one
say = lambda found, empty, rc=0: {"out": found if isinstance(found, str) else J(found), "log": empty if isinstance(empty, str) else J(empty), "rc": rc}
sast = lambda rule, rc=0, f="x": say(sarif(rule, f), sarif(), rc)
sem = lambda rule: say({"results": [{"check_id": rule, "path": "app.py", "start": {"line": 1}, "extra": {"message": "m"}}] if rule else [], "errors": [], "paths": {"scanned": ["app.py"]}},
                       {"results": [], "errors": [], "paths": {"scanned": ["app.py"]}})
mob = lambda rule, f: {"r": {"metadata": {"severity": "ERROR", "description": "d"}, "files": [{"file_path": f, "match_lines": [1, 1]}]}} if rule else {}

# tool -> (the rule its row must have, its stub)
FOUND = {
    "trufflehog": ("AWS", sast("AWS", f="app.py")),
    "osv-scanner": ("OSV-1", say({"results": [{"source": {"path": "p"}, "packages": [{"package": {"name": "p", "version": "1"}, "vulnerabilities": [{"id": "OSV-1"}]}]}]}, {"results": []}, 1)),
    "semgrep": ("r1", sem("r1")),
    "trivy": ("CVE-T", say({"Results": [{"Target": "package-lock.json", "Vulnerabilities": [{"VulnerabilityID": "CVE-T", "PkgName": "p", "Severity": "HIGH"}]}]}, {"Results": []})),
    "zizmor": ("template-injection", say([{"ident": "template-injection", "desc": "d", "locations": [{"symbolic": {"key": {"Local": {"verbatim_path": ".github/workflows/ci.yml"}}}, "concrete": {"location": {"start_point": {"row": 4}}}}]}], [], 14)),
    "actionlint": ("kind-a", say([{"filepath": "./.github/workflows/ci.yml", "line": 3, "kind": "kind-a", "message": "m"}], [], 1)),
    "bandit": ("B602", say({"results": [{"filename": "./app.py", "line_number": 1, "test_id": "B602"}]}, {"results": []})),
    "govulncheck": ("GO-1", say('{"config":{}}\n' + J({"finding": {"osv": "GO-1", "trace": [{"module": "m", "package": "p", "function": "F"}]}}), '{"config":{}}')),
    "grype": ("CVE-G", say({"matches": [{"vulnerability": {"id": "CVE-G"}, "artifact": {"name": "p"}}]}, {"matches": []})),
    "checkov": ("CKV_X", say({"results": {"failed_checks": [{"check_id": "CKV_X", "check_name": "n", "file_line_range": [1, 1]}]}}, {"results": {"failed_checks": []}})),
    "hadolint": ("DL3006", say([{"file": "./Dockerfile", "line": 1, "code": "DL3006", "level": "warning"}], [])),
    "ruff-security": ("S301", say([{"filename": "app.py", "location": {"row": 1}, "code": "S301"}], [])),
    "eslint-security": ("security/detect-eval", say([{"filePath": "a.js", "messages": [{"ruleId": "security/detect-eval", "line": 1}]}], [], 1)),
    "kube-linter": ("KL", say({"Reports": [{"Object": {"Metadata": {"FilePath": "k8s.yaml"}}, "Check": "KL"}]}, {"Reports": []}, 1)),
    "kube-score": ("ks", say([{"file_name": "k8s.yaml", "checks": [{"grade": 1, "check": {"id": "ks"}}]}], [{"checks": []}], 1)),
    "tflint": ("TL", say({"issues": [{"rule": {"name": "TL"}, "range": {"filename": "main.tf"}}], "errors": []}, {"issues": [], "errors": []}, 2)),
    "cargo-audit": ("RUSTSEC-1", say({"vulnerabilities": {"found": True, "count": 1, "list": [{"advisory": {"id": "RUSTSEC-1"}, "package": {"name": "p"}}]}}, {"vulnerabilities": {"found": False, "count": 0, "list": []}}, 1)),
    "brakeman": ("BK", say({"warnings": [{"file": "app.rb", "line": 1, "check_name": "BK"}], "errors": []}, {"warnings": [], "errors": []})),
    "mobsfscan": ("r", say({"results": mob(1, "A.java"), "errors": []}, {"results": {}, "errors": []}, 1)),
    "njsscan": ("r", say({"nodejs": mob(1, "a.js"), "templates": {}, "errors": []}, {"nodejs": {}, "templates": {}, "errors": []}, 1)),
    "detect-secrets": ("Secret Keyword", say({"results": {"app.py": [{"type": "Secret Keyword", "line_number": 1}]}}, {"results": {}})),
    "cfn-lint": ("E1", say([{"Rule": {"Id": "E1"}, "Level": "Error", "Filename": "cfn.yaml", "Location": {"Start": {"LineNumber": 1}}}], [], 2)),
    "rubocop": ("Security/Eval", say({"files": [{"path": "app.rb", "offenses": [{"cop_name": "Security/Eval", "severity": "warning", "location": {"start_line": 1}}]}], "summary": {"offense_count": 1, "inspected_file_count": 1}},
                                     {"files": [], "summary": {"offense_count": 0, "inspected_file_count": 0}})),
    "sobelow": ("XSS", say({"findings": {"high_confidence": [{"type": "XSS", "file": "lib/a.ex"}], "medium_confidence": [], "low_confidence": []}, "total_findings": 1},
                           {"findings": {"high_confidence": [], "medium_confidence": [], "low_confidence": []}, "total_findings": 0}, 1)),
    "psalm": ("TaintedSql", say([{"file_name": "a.php", "line_from": 1, "type": "TaintedSql", "is_security": True}], [], 2)),
    "bundler-audit": ("insecure-source", say({"results": [{"type": "insecure_source", "source": "http://example.com"}]}, {"results": []}, 1)),
    "flawfinder": ("FF", sast("FF", f="a.c")),
    "devskim": ("DS", sast("DS")),
    "tfsec": ("TFS", sast("TFS", f="main.tf")),
    "ansible-lint": ("AL", sast("AL", 2, "playbooks/site.yml")),
    "pmd": ("PMD", sast("PMD", 4)),
    "solhint": ("SH", sast("SH", 1)),
    "scorecard": ("scorecard-SC", say({"checks": [{"name": "SC", "score": 1}]}, {"checks": [{"name": "SC", "score": 10}]})),
    "guarddog": ("threat-x", say({"results": {"threat-x": [{"location": "a.js:1"}]}, "errors": {}}, {"results": {"threat-x": []}})),
}
stubs = {t: s for t, (_, s) in FOUND.items()}
stubs["semgrep-repo"] = sem("repo1")
stubs["licensee"] = say({"licenses": [{"spdx_id": "MIT"}]}, {"licenses": []})
# these two answer on stderr
stubs["cargo-deny"] = {"once": 1, "log": J({"type": "diagnostic", "fields": {"severity": "error", "code": "banned"}}), "rc": 2}
stubs["cppcheck"] = {"once": 1, "log": '<?xml version="1.0"?><results version="2"><errors><error id="CPP" severity="error" msg="m"><location file="a.c" line="1"/></error></errors></results>'}

lock = lambda pk: J({"lockfileVersion": 3, "packages": pk})
base = {"Gemfile": 'gem "rails"\n', "mix.exs": "{:phoenix, \"1\"}\n", "psalm.xml": "<psalm/>\n", "eslint.config.js": "// security\n", "AndroidManifest.xml": "<m/>\n",
        ".semgrep.yml": "rules: []\n", ".gitignore": "node_modules\n", "package-lock.json": lock({})}
files = {n: "x\n" for n in "app.py a.js a.c A.java a.php lib/a.ex app.rb C.sol main.go Cargo.lock Gemfile.lock LICENSE .github/workflows/ci.yml".split()}
files.update({"go.mod": "module example.com/m\n", "main.tf": "x\n", "Dockerfile": "FROM alpine\n", "sbom.json": "{}\n", "k8s.yaml": "apiVersion: v1\nkind: Pod\n",
              "cfn.yaml": "AWSTemplateFormatVersion: 1\n", "playbooks/site.yml": "- hosts: all\n", "package-lock.json": lock({"node_modules/left": {"version": "1.0.0"}})})
rows, text = scan(files, stubs, base, {"node_modules/.bin/eslint": "stub", "node_modules/left/package.json": '{"version":"1.0.0"}'}, env={"REVIEW_OSV": "1", "REVIEW_TEST_CMD": "true"})
for tool, (rule, _) in FOUND.items():
    found, gaps = of(rows, tool)
    check(tool, rule in found and not gaps, (found, gaps))
check("semgrep repository rules", "repo.repo1" in of(rows, "semgrep")[0] and not of(rows, "semgrep")[1], of(rows, "semgrep"))
check("licensee", "licensee detected MIT" in text, [x for x in text.splitlines() if "licensee" in x])
for tool, rule in (("cargo-deny", "banned"), ("cppcheck", "CPP")):
    check(f"{tool} answers on stderr", of(rows, tool) == ([rule], []), of(rows, tool))

# the passive route and the opt-in scorecard route
dast = {"REVIEW_DAST_URL": "http://localhost:1/", "REVIEW_SCORECARD": "1", "GITHUB_TOKEN": "x"}
git_base = {"a.txt": "x\n"}
stubs = {"nuclei": {}, "scorecard": FOUND["scorecard"][1]}
rows, text = scan({"b.txt": "x\n"}, stubs, git_base, env=dast)
check("nuclei without a finding is clean", "no templates matched" not in text and not [r for r in rows if r["tool"] == "nuclei"], of(rows, "nuclei"))

# a scanner that cannot say what it says on a clean run is never clean
one = lambda tool, stubs, files, **kw: of(scan(files, {tool: stubs}, **kw)[0], tool)
tf = {"main.tf": "x\n"}
found, gaps = one("tfsec", {"out": sarif(), "log": "Error: failed to parse main.tf"}, tf)
check("tfsec error line in the log", not found and gaps and "tfsec reported an error" in gaps[0], (found, gaps))
go = {"go.mod": "module example.com/m\n", "main.go": "package main\n"}
check("staticcheck without any text is clean", one("staticcheck", {}, go) == ([], []), one("staticcheck", {}, go))
found, gaps = one("staticcheck", {"log": "warning: something"}, go)
check("staticcheck with text in its log only", not found and gaps, (found, gaps))
found, gaps = one("bandit", {"log": J({"results": []})}, {"app.py": "x\n"})
check("empty answer beside a full log", not found and gaps == ["unparseable output"], (found, gaps))

# reasons that only the log tells
_, text = scan({"go.mod": "module example.com/m\n"}, {"osv-scanner": {"log": "no offline version of the database", "rc": 127}}, env={"REVIEW_OSV": "1"})
check("osv-scanner's missing offline database is named", "no offline DB for the ecosystem" in text, text[-600:])
_, text = scan({"a.txt": "x\n"}, {"trivy": {"log": "failed to open DB", "rc": 1}})
check("trivy's missing database is named", "trivy: NOT CHECKED, warm the DB" in text, text[-600:])
rows, text = scan({"a.txt": "x\n"}, {"trivy": {"log": "dial tcp: no such host", "rc": 1}, "trivy-secret": {"out": J({"Results": []})}})
check("trivy's unreachable bundle still gives the secret pass", "secret-only (misconfig bundle unreachable)" in text and not of(rows, "trivy")[1], (of(rows, "trivy"), text[-600:]))

# the time limit, and a second file after one with a finding
found, gaps = one("zizmor", {"sleep": 30}, {".github/workflows/ci.yml": "on: push\n"}, args=("--timeout", "3"))
check("time limit", not found and gaps == ["timeout 3s"], (found, gaps))
docker = {"Dockerfile": "FROM alpine\n", "z.dockerfile": "FROM alpine\n"}
found, gaps = one("hadolint", {**FOUND["hadolint"][1], "only": "/Dockerfile"}, docker)
rows, text = scan(docker, {"hadolint": {**FOUND["hadolint"][1], "only": "/Dockerfile"}})
left = [r["file"] for r in rows if r["tool"] == "hadolint" and r["rule"] == "DL3006"]
check("no row left over for the next file", left == ["Dockerfile"] and "hadolint (unparseable output)" in text, (left, [x for x in text.splitlines() if "NOT RUN" in x]))

# a long plain-text log beside a good answer: the inspected-file count is read from the answer
rows, _ = scan({"app.rb": "x\n"}, {"rubocop": {**FOUND["rubocop"][1], "log": "warning: a long plain line of the log\n" * 250}})
check("rubocop with a long plain log", of(rows, "rubocop") == (["Security/Eval"], []), of(rows, "rubocop"))

# the two streams cannot be joined: not run, and a scanner that ran into its time limit still says so
found, gaps = one("tfsec", {"out": sarif(), "log": "Error: failed to parse main.tf"}, tf, nojoin=True)
check("failed join is not a run", not found and gaps == ["exit 125"], (found, gaps))
found, gaps = one("zizmor", {"sleep": 30}, {".github/workflows/ci.yml": "on: push\n"}, args=("--timeout", "3"), nojoin=True)
check("failed join keeps the time limit", not found and gaps == ["timeout 3s"], (found, gaps))

if FAILED:
    sys.exit(f"{len(FAILED)} failed: {', '.join(FAILED)}")
print("ok: every scanner's answer is read apart from its log")
