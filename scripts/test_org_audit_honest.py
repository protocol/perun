#!/usr/bin/env python3
"""Tests: the audit page never shows an unfinished check as clean. A secret history scan that git stopped (exit 0) is a
not-checked row; a switched-off registry pack is one not-checked row; tool ratings reach the page; a summary with no
repository and a check stopped by its own time limit are worded as such; every result file records what was used.
Scanners are stubs on PATH, repos are local file:// fixtures: no network; every name is fictional."""
import glob, importlib.util, json, os, shutil, subprocess, sys, tempfile

SKILL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review")
D = os.path.join(SKILL, "scripts", "org_audit_driver.py")
RC = os.path.join(SKILL, "scripts", "review_checks.sh")
G = ["git", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com"]
CUT = "history not read to its end"
FULL = CUT + ": the clone left out a file over 5 MB"
FAILS = []


def check(ok, msg):
    if not ok:
        FAILS.append(msg)


def sh(*c, **kw):
    return subprocess.run(c, capture_output=True, text=True, **kw)


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


def load(path):
    spec = importlib.util.spec_from_file_location("oad", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def repo(path, name="a.txt"):
    write(os.path.join(path, name), "FROM scratch\n")
    for c in (["git", "init", "-q", path], G + ["-C", path, "add", "-A"], G + ["-C", path, "commit", "-qm", "c"]):
        assert sh(*c).returncode == 0, c


def scan(t, tag, tool, body, name="a.txt"):
    """Rows of the real review_checks.sh over a one-file repo, with a stub `tool` first on PATH."""
    stub, tree = os.path.join(t, "bin-" + tag), os.path.join(t, "tree-" + tag)
    write(os.path.join(stub, tool), "#!/usr/bin/env bash\n" + body, 0o755)
    repo(tree, name)
    os.symlink(sys.executable, os.path.join(stub, "python3"))  # no installed scanner on PATH
    r = sh("bash", RC, "--repo", tree, "--full", "--full-history", env=dict(os.environ, PATH=os.pathsep.join((stub, "/usr/bin", "/bin")), REVIEW_OFFLINE="1"))
    return json.loads(r.stdout)


def gitleaks(errline):
    return ('[ "$1" = version ] && { echo 8.30.1; exit 0; }\nrep= h=0\nwhile [ $# -gt 0 ]; do case $1 in -r) rep=$2; shift ;; --no-git) h=1 ;; esac; shift; done\n'
            f'echo "[]" >"$rep"\n[ "$h" = 1 ] || echo "{errline}" >&2\n')


def history(t):
    for tag, line, want in (("cut", "ERR [git] fatal: could not fetch 0000 from promisor remote", True), ("ok", "INF 4 commits scanned", False)):
        got = [r["message"] for r in scan(t, tag, "gitleaks", gitleaks(line)) if r["tool"] == "gitleaks-history" and r["rule"] == "not-checked"]
        check(got == ([CUT] if want else []), f"history {tag}: {got}")


def ratings(t):
    body = ('[ "$1" = --version ] && { echo "Version: 0.50.0"; exit 0; }\n'
            'o=\nwhile [ $# -gt 0 ]; do case $1 in -o|--output) o=$2; shift ;; esac; shift; done\n'
            'j=\'{"Results":[{"Target":"Dockerfile","Misconfigurations":[{"ID":"DS026","Title":"keep","Severity":"HIGH"},{"ID":"DS001","Title":"bare"}]}]}\'\n'
            'if [ -n "$o" ]; then echo "$j" >"$o"; else echo "$j"; fi\n')
    M = load(D)
    rows = {r["rule"]: r for r in scan(t, "trivy", "trivy", body, "Dockerfile") if r["tool"] == "trivy"}
    check("DS026" in rows and M.severity(rows["DS026"]) == "high" and M.severity(rows.get("DS001", {})) == "none", f"trivy misconfiguration ratings: {rows}")
    for tool, message, want in (("njsscan", "ERROR: m", "high"), ("mobsfscan", "WARNING: m", "medium"), ("psalm", "error: m", "high"),
                                ("rubocop", "warning: m", "medium"), ("tflint", "notice: m", "low"), ("rubocop", "convention: m", "none"),
                                ("staticcheck", "error: m", "none"), ("cargo-deny", "error: m", "none")):
        got = M.severity({"tool": tool, "rule": "r", "message": message})
        check(got == want, f"{tool} {message!r}: {got}, want {want}")


def folder(t, tag, **repos):
    out = os.path.join(t, tag)
    for name, rows in repos.items():
        write(os.path.join(out, f"acme__{name}-20260101.json"), json.dumps(rows))
    write(os.path.join(out, "summary-20260101.tsv"), "repo\tstatus\tfindings\tnot_checked_or_reason\n" + "".join(f"acme/{n}\tOK\t0\t-\n" for n in repos))
    return out


def wording(t):
    M = load(D)
    page = M.render(folder(t, "header"))
    check("Every check that applied ran." not in page and "No repository was checked." in page, page)
    row = {"rule": "not-checked", "file": "", "line": 0, "message": "timeout 60s", "tool": "bandit"}
    page = M.render(folder(t, "slow", a=[row]))
    check("| `bandit` | 1 | timed out |" in page, page)


def driven(t):
    """One real driver run with a stub review_checks.sh over a repo whose history holds a file over 5 MB."""
    src = os.path.join(t, "src")
    repo(src)
    with open(os.path.join(src, "big"), "wb") as f:
        f.write(os.urandom(6_000_000))
    for c in (["add", "big"], ["commit", "-qm", "big"], ["rm", "-q", "big"], ["commit", "-qm", "gone"]):
        sh(*G, "-C", src, *c)
    bare = os.path.join(t, "acme", "widgets.git")
    sh("git", "clone", "-q", "--bare", src, bare)
    sh("git", "-C", bare, "config", "uploadpack.allowFilter", "true")
    write(os.path.join(t, "rc.sh"), "echo '" + json.dumps([{"file": "", "line": 0, "rule": "not-checked", "message": CUT, "text": "t", "tool": "gitleaks-history"}]) + "'\n")
    write(os.path.join(t, "repos.txt"), "acme/widgets\n")
    env = dict(os.environ, ORG_AUDIT_BASE_URL="file://" + t, ORG_AUDIT_REVIEW_CHECKS=os.path.join(t, "rc.sh"), REVIEW_SEMGREP_REGISTRY="0")
    out = os.path.join(t, "out")
    r = sh(sys.executable, D, "--repos", os.path.join(t, "repos.txt"), "--out", out, env=env)
    found = glob.glob(out + "/acme__widgets-*.json")
    check(r.returncode == 0 and len(found) == 1, f"driver run: {r.returncode} {r.stderr}")
    if not found:
        return
    with open(found[0]) as f:
        rows = json.load(f)
    by = {}
    for x in rows:
        by.setdefault(x["tool"], []).append(x)
    check([x["message"] for x in by.get("gitleaks-history", [])] == [FULL], f"one history row that says why: {by.get('gitleaks-history')}")
    pack = [x["message"] for x in by.get("semgrep", [])]
    check(len(pack) == 1 and pack[0].startswith("p/default registry pack not run"), f"registry pack switched off: {pack}")
    info = by.get("perun", [{}])[0]
    check(len(info.get("checks_sha256", "")) == 64 and info.get("version", "unknown") != "unknown" and info.get("commit"), f"what was used: {info}")
    check(r.stdout.splitlines()[1].split("\t")[2] == "0", f"the record is no finding: {r.stdout}")
    with open(glob.glob(out + "/PAGE-*.md")[0]) as f:
        page = f.read()
    check(f"| `git-clone`, `gitleaks-history` | 1 | {FULL} |" in page and "registry pack switched off" in page, page)
    check(f"checks `{info.get('checks_sha256', '?')[:12]}`" in page and f"Perun `{info.get('version')}`" in page and "cannot be compared" not in page, page)


def used(t):
    skill = os.path.join(t, "skill")
    for part in ("scripts", "templates"):
        shutil.copytree(os.path.join(SKILL, part), os.path.join(skill, part), ignore=shutil.ignore_patterns("__pycache__"))
    write(os.path.join(skill, "VERSION"), "9.9.9\n")
    M = load(os.path.join(skill, "scripts", "org_audit_driver.py"))
    if not hasattr(M, "used"):
        return check(False, "no record of the rules and version used")
    first = M.used()
    check(first["version"] == "9.9.9" and first["commit"] == "unknown", f"installed copy: {first}")
    rule = sorted(glob.glob(os.path.join(skill, "templates", "semgrep-taint", "*.y*ml")))[0]
    os.utime(rule, (0, 0))
    write(os.path.join(skill, "scripts", "test_new.py"), "x\n")
    write(os.path.join(skill, "scripts", "__pycache__", "a.pyc"), "x\n")
    check(M.used() == first, "a touched file, a test or a cache changes nothing")
    with open(rule, "a") as f:
        f.write("\n# changed\n")
    second = M.used()
    check(second["checks_sha256"] != first["checks_sha256"] and second["version"] == "9.9.9", "a changed rule file changes the value")
    page = M.render(folder(t, "two", a=[first], b=[second], c=[first]))
    check(page.count(first["checks_sha256"][:12]) == 1 and page.count(second["checks_sha256"][:12]) == 1 and "cannot be compared" in page, page)
    page = M.render(folder(t, "old", a=[first], b=[]))
    check("not recorded" in page and "cannot be compared" in page, page)


def record(t):
    """A copy of Perun inside another repository, updated in place after the first of two scans, then without a rule file."""
    outer = os.path.join(t, "outer")
    skill = os.path.join(outer, "perun", ".claude", "skills", "deep-code-review")
    for part in ("scripts", "templates"):
        shutil.copytree(os.path.join(SKILL, part), os.path.join(skill, part), ignore=shutil.ignore_patterns("__pycache__"))
    write(os.path.join(skill, "VERSION"), "9.9.8\n")
    write(os.path.join(outer, "perun", "scripts", "perun_marker.py"), "")
    repo(outer)
    for name in ("one", "two"):
        repo(os.path.join(t, name))
        sh("git", "clone", "-q", "--bare", os.path.join(t, name), os.path.join(t, "acme", name + ".git"))
    stop = {"file": "", "line": 0, "rule": "not-checked", "message": CUT, "text": "t", "tool": "gitleaks-history"}
    write(os.path.join(t, "rc.sh"), f"echo 9.9.9 >'{skill}/VERSION'\necho '{json.dumps([stop])}'\n")
    write(os.path.join(t, "repos.txt"), "acme/one\nacme/two\n")

    def drive(tag):
        out = os.path.join(t, tag)
        r = sh(sys.executable, os.path.join(skill, "scripts", "org_audit_driver.py"), "--repos", os.path.join(t, "repos.txt"), "--out", out,
               env=dict(os.environ, ORG_AUDIT_BASE_URL="file://" + t, ORG_AUDIT_REVIEW_CHECKS=os.path.join(t, "rc.sh")))
        page = (glob.glob(out + "/PAGE-*.md") + [""])[0]
        return r, [json.load(open(f)) for f in sorted(glob.glob(out + "/acme__*.json"))], open(page).read() if os.path.exists(page) else ""

    r, files, page = drive("moved")
    made = [x for rows in files for x in rows if x["rule"] == "scan-info"]
    check([x["version"] for x in made] == ["9.9.8", "9.9.9"] and "cannot be compared" in page, f"an update during the run is recorded: {made} {r.stderr}")
    check({x["commit"] for x in made} == {"unknown"}, f"the commit of the repository around the copy is not Perun's: {made}")
    got = [x["message"] for rows in files for x in rows if x["tool"] == "gitleaks-history"]
    check(got == [CUT, CUT] and f"| `gitleaks-history` | 2 | {CUT}: git stopped |" in page, f"no file was left out, so none is named: {got} {page}")
    os.remove(os.path.join(skill, "templates", "gitleaks.toml"))
    r, files, page = drive("broken")
    check(r.returncode == 1 and r.stdout.count("\tFAILED\t") == 2 and "Traceback" not in r.stderr and "NOT CHECKED" in page, f"a missing rule file is a FAILED row: {r.stdout} {r.stderr}")


def sweep(t):
    """The rating in front of a trivy misconfiguration does not make a known finding new in the recurring sweep."""
    A = load(os.path.join(SKILL, "scripts", "audit_sweep.py"))
    fp = lambda text: A.fingerprint("r", {"tool": "trivy", "rule": "r", "file": "f", "text": text})
    check(fp("DS026: high: keep") == fp("DS026: unrated: keep") == fp("DS026: keep"), "a misconfiguration row keeps its fingerprint")
    check(fp("CVE-1: high: a@1.0: t") != fp("CVE-1: a@1.0: t"), "the fingerprint of an advisory row does not change")


def main():
    for case in (history, ratings, wording, driven, used, record, sweep):
        with tempfile.TemporaryDirectory() as t:
            case(t)
    if FAILS:
        sys.exit("FAIL:\n" + "\n".join(FAILS))
    print("ok org_audit_honest")


if __name__ == "__main__":
    main()
