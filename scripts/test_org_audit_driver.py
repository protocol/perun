#!/usr/bin/env python3
"""Tests: org_audit_driver.py against local file:// fixture repos and a stub review_checks.sh. Checks: a good repo is
scanned from a full (unshallowed) clone with --full-history, --full and no --tests, semgrep set to the bundled rules
plus the cached pack; NOT CHECKED tools are listed; a missing repo and a bad name are FAILED rows with exit 1; a repo-local
.gitleaks.toml/.gitleaksignore and every symlink are gone from the scanned tree and HEAD; a one-commit repo works; a
failing config-strip commit fails closed; a duplicate output name is FAILED; an empty list exits 2; the temp clone is
removed. Also: the REAL review_checks.sh runs end to end on a file:// repo; owner/.github is accepted, owner/.. rejected; a failing review_checks puts its last stderr line in the reason. The page: counts, severity only from
the row, inert text, no secrets, cut list,
broken files, same bytes twice. No network; every name is fictional."""
import base64, glob, importlib.util, json, os, re, shutil, subprocess, sys, tempfile

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts", "org_audit_driver.py")
STUB = """#!/usr/bin/env bash
{ echo "$*"; echo "${REVIEW_SEMGREP_CONFIG-unset} ${REVIEW_SEMGREP_REGISTRY-unset}"; git -C "$2" rev-list --count HEAD; echo "$2"
  ls -A "$2" | grep -c "^.gitleaks"; git -C "$2" ls-tree HEAD --name-only | grep -c "^.gitleaks"
  find "$2" -name .git -prune -o -type l -print | wc -l | tr -d ' '; } >"$STUB_LOG"
echo "NOT CHECKED: gitleaks (install: brew install gitleaks)" >&2
echo '[{"file":"a.txt","line":1,"rule":"r","message":"m","text":"r: m","tool":"t"}]'
"""
N = [0]


def sh(*c, **kw):
    return subprocess.run(c, capture_output=True, text=True, **kw)


def check(ok, msg):
    N[0] += 1
    if not ok:
        sys.exit("FAIL: " + msg)


def drive(t, names, env, tag):
    repos, out = os.path.join(t, f"repos-{tag}.txt"), os.path.join(t, f"out-{tag}")
    open(repos, "w").write(names)
    r = sh(sys.executable, D, "--repos", repos, "--out", out, env=env)
    return r, out, {l.split("\t")[0]: l.split("\t") for l in r.stdout.splitlines()[1:]}


def mk(t, name, commits, link=False):
    src, bare = os.path.join(t, "src-" + name), os.path.join(t, "acme", name + ".git")
    g = ["git", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com"]
    sh("git", "init", "-q", src)
    for i in range(commits):
        open(os.path.join(src, "a.txt"), "w").write(str(i))
        open(os.path.join(src, ".gitleaks.toml"), "w").write("[allowlist]\npaths=['a.txt']\n")
        open(os.path.join(src, ".gitleaksignore"), "w").write("x\n")
        if link and not os.path.islink(os.path.join(src, "lnk")):
            os.symlink("/etc/hosts", os.path.join(src, "lnk"))
        sh(*g, "-C", src, "add", "-A"), sh(*g, "-C", src, "commit", "-qm", f"c{i}")
    os.makedirs(os.path.dirname(bare), exist_ok=True)
    sh("git", "clone", "-q", "--bare", src, bare)


SPEC = importlib.util.spec_from_file_location("oad", D)
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def row(rule="r", file="a.py", line=1, message="m", tool="t", **kw):
    return dict(kw, rule=rule, file=file, line=line, message=message, tool=tool)


def nc(tool, file=""):
    return row("not-checked", file, 0, "why", tool)


def folder(t, tag, day="20260101", **repos):
    """A result folder by hand: name=list of rows, a str (raw file text), None (no file) or a ("FAILED", reason) tuple."""
    out = os.path.join(t, tag)
    os.makedirs(out)
    lines = ["repo\tstatus\tfindings\tnot_checked_or_reason"]
    for name, rows in repos.items():
        if isinstance(rows, tuple):
            lines.append(f"acme/{name}\tFAILED\t-\t{rows[1]}")
            continue
        lines.append(f"acme/{name}\tOK\t0\t-")
        if rows is not None:
            open(os.path.join(out, f"acme__{name}-{day}.json"), "w").write(rows if isinstance(rows, str) else json.dumps(rows))
    open(os.path.join(out, f"summary-{day}.tsv"), "w").write("\n".join(lines) + "\n")
    return out


def line_of(page, repo):
    return next(l for l in page.splitlines() if l.startswith(f"| `acme/{repo}`"))


def page_tests(t):
    empty = os.path.join(t, "empty")
    os.makedirs(empty)
    r = sh(sys.executable, D, "--page", "--out", empty)
    check(r.returncode == 2 and "no summary" in r.stderr and "Traceback" not in r.stderr and not os.listdir(empty), f"empty folder: {r.returncode} {r.stderr}")
    open(os.path.join(empty, "summary-20260101.tsv"), "w").write("<html>\nnot found\n")
    r = sh(sys.executable, D, "--page", "--out", empty)
    check(r.returncode == 2 and "is not a summary" in r.stderr and not glob.glob(empty + "/PAGE*"), f"damaged summary: {r.stderr}")
    page = M.render(folder(t, "own", ok=[nc("own-files")]))
    check("| `acme/ok` | checked fully |" in page and "Every check that applied ran." in page and "own-files" not in page, page)
    page = M.render(folder(t, "clean", ok=[]))
    check(page.startswith("**1 repository: 1 checked fully, 0 partly, 0 not at all. 0 findings rated critical or high, in 0 repositories.** 0 findings have no rating."), page)
    check("| `acme/ok` | checked fully | 0 | 0 | 0 | 0 | 0 | 0 |" in page and "Every check that applied ran." in page, page)
    rated = [row(severity="critical"), row("s", line=2, message="x [CWE-78, high] [also reported by: b r]"), row("d", message="medium: pkg@1.0: t"),
             row("missing-auth", tool="route-auth"), row("z", message="HIGH risk, critical!"), row("e", message="x [CWE-1, error]"),
             row("w", message="x [CWE-1, warning]"), row("n", message="high: left-pad"), row("l", message="error: lint"), row("g", severity="low"), row("not-checked", "", 0, "off by default (license)", "codeql")]
    page = M.render(folder(t, "sev", a=rated, b=("FAILED", "clone failed (exit 128): SECRETTAIL"), c="{not json", d=None, e="[1]"))
    check(line_of(page, "a") == "| `acme/a` | checked partly | 1 | 4 | 2 | 1 | 2 | 1 |", page)
    check("5 repositories: 0 checked fully, 1 partly (1 only because of checks that are off by default), 4 not at all. 5 findings rated critical or high, in 1 repository.** 2 findings" in page, page)
    # a rule that a check of this repository calls HIGH is rated high although review_checks.sh drops the word; its MED and LEAD rules are not
    src = lambda f: open(os.path.join(os.path.dirname(D), f)).read()
    own = [("sql-policy", r) for r in re.findall(r'"HIGH", "([a-z-]+)"', src("sql_policy_map.py"))]
    own += [("tenant-scope", r.replace(" ", "-")) for r in re.findall(r'"HIGH", f"([a-z ]+):', src("tenant_scope_check.py"))]
    check(len(own) > 3 and {M.severity(row(r, tool=n)) for n, r in own} == {"high"}, f"HIGH rules of the bundled checks: {own}")
    leads = ("sql-policy", "anon-insert-policy"), ("tenant-scope", "model-missing-tenant-key"), ("tenant-scope", "tenant-list-lead")
    check({M.severity(row(r, tool=n)) for n, r in leads} == {"none"}, "a lead is not rated")
    skipped = re.search(r'"message": "(blob over [^"]+)"', open(D).read())[1]  # git log and with it the history scan stop at such a blob
    check(M.why([skipped]).startswith("history not read to its end"), M.why([skipped]))
    for name in "cde":
        check(f"`acme/{name}`: not checked at all (`result file missing or unreadable`)" in page, page)
        check(line_of(page, name) == f"| `acme/{name}` | NOT CHECKED | - | - | - | - | - | - |", page)
    check("clone failed (exit 128)" in page and "SECRETTAIL" not in page, "reason tail leaked")
    check("| `codeql` | 1 | off by default |" in page and "not-checked" not in page, page)
    check(page.index("| critical |") < page.index("| high |"), "critical first")
    evil = "x|y\n[click](http://example.com) `</b>\u2028\u202e"
    s3 = "AKIA" + "Q" * 16
    page = M.render(folder(t, "evil", a=[row(evil, evil, 2, evil, evil, severity="high"), nc(evil), row("aws-access-token", "k.env", 7, s3, "gitleaks", severity="high", text=s3, secret=s3)]))
    check(s3 not in page and "| high | `acme/a` | `aws-access-token` | `k.env:7` |" in page, page)
    check("\u2028" not in page and "\u202e" not in page and all(l.count("|") in (0, 4, 5, 9) for l in page.splitlines()), page)
    spans = "".join(page.split("`")[::2])  # everything outside a code span
    check("click" not in spans and "example.com" not in spans and "</b>" not in spans, "scanned text outside a code span")
    page = M.render(folder(t, "cut", a=[row(line=i, severity="high") for i in range(1, 54)]))
    check(page.count("| high |") == 50 and "3 more places are not shown" in page, "cut list")
    twice = [row("github-pat", severity="high"), row("Github", severity="critical"), row("github-pat", severity="high")]
    page = M.render(folder(t, "place", a=twice + [nc("devskim"), row("not-checked", "", 0, "SKIPPED: no *.sql", "sql-policy")]))
    check("| critical | `acme/a` | `Github`, `github-pat` | `a.py:1` |" in page and "3 findings rated" in page, page)
    check("| `sql-policy` | 1 | found nothing it can read |" in page and "| `devskim` | 1 | failed or covered only part |" in page, page)
    gaps = [row("not-checked", "", 0, "timed out after 9s", "jq"), row("not-checked", "", 0, "timed out after 9s", "ruff")]
    check("| `jq`, `ruff` | 1 | timed out |" in M.render(folder(t, "grouped", a=gaps)), "checks with one reason share a row")
    pack = row("not-checked", ".", 0, "p/default registry pack not run (no local snapshot)", "semgrep")
    page = M.render(folder(t, "p2", a=[pack]))
    check("| `semgrep` | 1 |" in page, page)
    # a scan killed at --timeout says so, names the repository and keeps the rows with a hidden sixth column (secrets, dependencies)
    os.makedirs(os.path.join(t, "rc", "review.x"))
    open(os.path.join(t, "rc", "review.x", "raw"), "w").write("gitleaks\tk.env\t7\taws-access-token\tkey found\thash\ngitleaks\tk.env\t7\taws-access-token\tkey found\tother\nbandit\ta.py\t1\tB1\tm\n")
    open(os.path.join(t, "rc", "review.x", "progress"), "w").write("start gitleaks 1\ndone gitleaks 2\nstart jq 3\n")
    late = M.timed_out(os.path.join(t, "rc"), 9, "unused")
    check([x["tool"] for x in late] == ["gitleaks", "bandit", "jq", "review_checks"], f"rows of a killed scan: {late}")
    page = M.render(folder(t, "cut2", a=late, b=("FAILED", "x")))
    check(line_of(page, "a") == "| `acme/a` | SCAN CUT OFF | 0 | 0 | 0 | 0 | 2 | unknown |", page)
    check("0 partly, 1 cut off, 1 not at all" in page and "- `acme/a`: scan cut off by the time limit." in page and "into another `--out` folder" in page and "`review_checks`" not in page, page)
    check("No finding is rated critical or high. 2 findings have no rating" in page and "`jq`" not in page, page)
    check("No repository was checked." in M.render(folder(t, "none", a=("FAILED", "x"))), "nothing checked must not read as clean")
    # a check with nothing to read is listed but is no gap; a repeated name keeps the scanned entry
    idle = folder(t, "idle", a=[row("not-checked", "", 0, "SKIPPED: no SQL files", "sql-policy")])
    open(os.path.join(idle, "summary-20260101.tsv"), "a").write("acme/a\tFAILED\t-\toutput name collision with an earlier repo\n")
    page = M.render(idle)
    check(line_of(page, "a") == "| `acme/a` | checked fully | 0 | 0 | 0 | 0 | 0 | 0 |" and "| `sql-policy` | 1 | found nothing it can read |" in page, page)
    # CLI: --page renders an existing folder again, byte for byte, and no message text reaches it
    b = folder(t, "again", a=[row()])
    r = sh(sys.executable, D, "--page", "--out", b)
    one = open(os.path.join(b, "PAGE-20260101.md"), "rb").read()
    check(r.returncode == 0 and sh(sys.executable, D, "--page", "--out", b).returncode == 0 and open(os.path.join(b, "PAGE-20260101.md"), "rb").read() == one == M.render(b).encode(), r.stderr)
    # set order differs between processes: the page must not
    many = folder(t, "seeds", a=[nc(c) for c in "abcdefgh"] + [nc("i", "x"), row("not-checked", "", 0, "SKIPPED: n", "j"), row("not-checked", "", 0, "timed out", "k"), row("not-checked", "", 0, "install: n", "l"), row("p", severity="high"), row("q", severity="high")])
    pages = set()
    for seed in "1234":
        sh(sys.executable, D, "--page", "--out", many, env=dict(os.environ, PYTHONHASHSEED=seed))
        pages.add(open(os.path.join(many, "PAGE-20260101.md"), "rb").read())
    check(len(pages) == 1, "page bytes depend on set order")


def main():
    with tempfile.TemporaryDirectory() as t:
        mk(t, "widgets", 2, link=True)
        mk(t, "solo", 1)
        stub, log = os.path.join(t, "rc.sh"), os.path.join(t, "log")
        open(stub, "w").write(STUB)
        env = dict({k: v for k, v in os.environ.items() if not k.startswith("REVIEW_SEMGREP_")}, ORG_AUDIT_BASE_URL="file://" + t, ORG_AUDIT_REVIEW_CHECKS=stub, STUB_LOG=log)
        r, out, rows = drive(t, "# c\nacme/widgets\nacme/missing\nbad name\n", env, "a")
        check(r.returncode == 1, f"exit 1 expected on failed rows, got {r.returncode}: {r.stderr}")
        check(rows["acme/widgets"][1:3] == ["OK", "1"], f"good row: {rows['acme/widgets']}")
        check("gitleaks" in rows["acme/widgets"][3], "NOT CHECKED tool not listed")
        check(rows["acme/missing"][1] == "FAILED" and rows["bad name"][1] == "FAILED", "failed rows missing")
        flags, sg, n, clone, wt, hd, ln = open(log).read().splitlines()
        check("--full-history" in flags and "--tests" not in flags, f"flags: {flags}")
        check("--full --full-history" in flags and "--base" not in flags, "want --full, no --base")
        check(sg == "unset cached", f"semgrep not set to the bundled rules plus the cached pack: {sg}")
        check(n == "3", f"want 2 history commits + 1 strip commit: {n}")
        check(wt == "0" and hd == "0", f"repo-local gitleaks config still present: tree {wt}, HEAD {hd}")
        check(ln == "0", f"symlink left in scanned tree: {ln}")
        check(not os.path.exists(clone), "temp clone not cleaned")
        check(len(glob.glob(out + "/acme__widgets-*.json")) == 1 and glob.glob(out + "/summary-*.tsv"), "result files")
        page = open(glob.glob(out + "/PAGE-*.md")[0]).read()
        check("3 repositories: 1 checked fully, 0 partly, 2 not at all." in page, f"page after a batch: {page}")
        # a scanner that only stderr names as not installed becomes a not-checked row, once
        miss = os.path.join(t, "miss.sh")
        open(miss, "w").write('#!/usr/bin/env bash\nfor x in gitleaks ruff/pyflakes jq gitleaks; do echo "review_checks: not run: $x (not installed)" >&2; done\n'
                              'echo "review_checks: trivy: secret-only (misconfig bundle unreachable)" >&2\n'
                              'echo \'[{"file":"","line":0,"rule":"not-checked","message":"m","tool":"jq"}]\'\n')
        r, o2, rows = drive(t, "acme/solo\n", dict(env, ORG_AUDIT_REVIEW_CHECKS=miss), "m")
        got = [x["tool"] for x in json.load(open(glob.glob(o2 + "/acme__solo-*.json")[0])) if x["rule"] != "scan-info"]
        check(got == ["jq", "gitleaks", "ruff/pyflakes", "trivy"] and "gitleaks (not installed)" in rows["acme/solo"][3], f"missing tools: {got} {rows}")
        page_tests(t)
        # one-commit repo (nothing to unshallow) scans fine
        r, _, rows = drive(t, "acme/solo\n", env, "b")
        check(r.returncode == 0 and rows["acme/solo"][1] == "OK", f"one-commit repo: {r.stdout} {r.stderr}")
        # duplicate output name is FAILED, first still OK
        r, _, _ = drive(t, "acme/solo\nacme/solo\n", env, "c")
        check(r.returncode == 1 and r.stdout.count("collision") == 1, f"collision: {r.stdout}")
        # empty / comment-only list exits 2
        r, _, _ = drive(t, "# nothing\n\n", env, "d")
        check(r.returncode == 2, f"empty list exit {r.returncode}")
        # a failing strip commit fails closed
        wrap = os.path.join(t, "bin")
        os.makedirs(wrap)
        real = shutil.which("git")
        open(os.path.join(wrap, "git"), "w").write(f'#!/bin/sh\ncase " $* " in *" commit "*) exit 1;; esac\nexec {real} "$@"\n')
        os.chmod(os.path.join(wrap, "git"), 0o755)
        r, _, rows = drive(t, "acme/solo\n", dict(env, PATH=wrap + ":" + os.environ["PATH"]), "e")
        check(r.returncode == 1 and rows["acme/solo"][1] == "FAILED" and "commit" in rows["acme/solo"][3], f"strip commit failure: {r.stdout}")
        # real review_checks.sh, no override: scan completes (fails if --base gets the empty-tree hash)
        mk(t, ".github", 1)
        renv = {k: v for k, v in env.items() if k != "ORG_AUDIT_REVIEW_CHECKS"}
        r, _, rows = drive(t, "acme/.github\nacme/..\nacme/.\n", renv, "f")
        check(rows["acme/.github"][1] == "OK", f"real review_checks / dot repo: {r.stdout} {r.stderr}")
        check(rows["acme/.."][1] == "FAILED" and "bad repo name" in rows["acme/.."][3], "owner/.. accepted")
        check(rows["acme/."][1] == "FAILED", "owner/. accepted")
        # a failing review_checks: last non-empty stderr line lands in the reason, tabs/newlines gone, cut at 200
        bad = os.path.join(t, "bad.sh")
        open(bad, "w").write('#!/usr/bin/env bash\necho first >&2\nprintf "boom\\t%0300d\\n\\n" 0 >&2\nexit 3\n')
        r, _, rows = drive(t, "acme/solo\n", dict(env, ORG_AUDIT_REVIEW_CHECKS=bad), "g")
        reason = rows["acme/solo"][3]
        check("(exit 3): boom 000" in reason and "first" not in reason and len(reason) < 260, f"stderr in reason: {reason}")
        # private-clone token: scoped to clone/fetch only, never leaked
        tok = "sentinel-tok-9f3a"
        hdr = "Authorization: Basic " + base64.b64encode(f"x-access-token:{tok}".encode()).decode()
        glog, gw = os.path.join(t, "glog"), os.path.join(t, "gbin")
        os.makedirs(gw)
        open(os.path.join(gw, "git"), "w").write(f'#!/bin/sh\ncase " $* " in *" clone "*) {{ echo "ARGV $*"; env | grep -E "^GIT_CONFIG_(COUNT|KEY|VALUE)" | sort; }} >>"{glog}";; esac\nexec {real} "$@"\n')
        os.chmod(os.path.join(gw, "git"), 0o755)
        senv = dict(env, ORG_AUDIT_TOKEN=tok, GH_TOKEN=tok, GITHUB_TOKEN=tok, GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="core.abbrev",
                    GIT_CONFIG_VALUE_0="7", GIT_CONFIG_KEY_1="core.quotepath", GIT_CONFIG_VALUE_1="false", PATH=gw + ":" + os.environ["PATH"])
        senv["ORG_AUDIT_REVIEW_CHECKS"] = vis = os.path.join(t, "vis.sh")
        open(vis, "w").write('#!/usr/bin/env bash\nenv | grep -E "^(ORG_AUDIT_TOKEN|GH_TOKEN|GITHUB_TOKEN|GIT_CONFIG_(COUNT|KEY|VALUE))" | sort >"$STUB_LOG"; echo "[]"\n')
        r, out, rows = drive(t, "acme/solo\nacme/missing\n", senv, "h")
        check(rows["acme/solo"][1] == "OK" and open(log).read() == "GIT_CONFIG_COUNT=2\nGIT_CONFIG_KEY_0=core.abbrev\nGIT_CONFIG_KEY_1=core.quotepath\nGIT_CONFIG_VALUE_0=7\nGIT_CONFIG_VALUE_1=false\n", f"scanner env: {open(log).read()!r}")
        g = open(glog).read()
        check(f"GIT_CONFIG_COUNT=3\nGIT_CONFIG_KEY_0=core.abbrev\nGIT_CONFIG_KEY_1=core.quotepath\nGIT_CONFIG_KEY_2=http.extraHeader\nGIT_CONFIG_VALUE_0=7\nGIT_CONFIG_VALUE_1=false\nGIT_CONFIG_VALUE_2={hdr}" in g and tok not in g.replace(hdr, "") and "ARGV" in g, "clone env lacks header or argv carries token")
        blob = r.stdout + r.stderr + "".join(open(f).read() for f in glob.glob(out + "/*"))
        check(tok not in blob and hdr.split()[-1] not in blob and rows["acme/missing"][1] == "FAILED", "token leaked in output")
        open(bad, "w").write(f'#!/usr/bin/env bash\necho "boom {tok} $(printf x:{tok} | true)" >&2\nexit 3\n')
        r, out, rows = drive(t, "acme/solo\n", dict(senv, ORG_AUDIT_REVIEW_CHECKS=bad), "i")
        check(rows["acme/solo"][1] == "FAILED" and tok not in r.stdout + r.stderr, "token in FAILED reason")
        check(os.stat(out).st_mode & 0o777 == 0o700, "out not 0700")
        os.chmod(out, 0o755)
        drive(t, "acme/solo\n", env, "i")
        check(os.stat(out).st_mode & 0o777 == 0o700, "existing out not chmod 0700")
        off = os.path.join(t, "off.sh")
        open(off, "w").write('#!/usr/bin/env bash\necho "offline=${REVIEW_OFFLINE:-unset}" >"$STUB_LOG"; echo "[]"\n')
        os.chmod(off, 0o755)
        drive(t, "acme/solo\n", dict(senv, ORG_AUDIT_REVIEW_CHECKS=off), "j")
        check(open(log).read() == "offline=1\n", "token set: review_checks lacks REVIEW_OFFLINE=1")
        drive(t, "acme/solo\n", dict(env, ORG_AUDIT_REVIEW_CHECKS=off), "k")
        check(open(log).read() == "offline=unset\n", "no token: REVIEW_OFFLINE set")
        # a "not-checked" row is not a finding, so the summary does not count it
        nco = os.path.join(t, "nc.sh")
        open(nco, "w").write('#!/usr/bin/env bash\necho \'[{"rule":"not-checked","message":"m","tool":"t"}]\'\n')
        _, _, rows = drive(t, "acme/solo\n", dict(env, ORG_AUDIT_REVIEW_CHECKS=nco), "l")
        check(rows["acme/solo"][2:] == ["0", "t (m)"], f"not-checked row counted as a finding: {rows['acme/solo']}")
        open(off, "w").write('#!/usr/bin/env bash\necho \'[{"file":"","line":0,"rule":"not-checked","message":"2 file(s) left out","tool":"own-files"}]\'\n')
        r, _, rows = drive(t, "acme/solo\n", dict(env, ORG_AUDIT_REVIEW_CHECKS=off), "m")
        check(rows["acme/solo"][1] == "OK" and "own-files" not in r.stdout, f"own-files listed as NOT CHECKED: {r.stdout}")
    print(f"Tests: {N[0]}/{N[0]}")


main()
