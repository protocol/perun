#!/usr/bin/env python3
"""org_audit_driver.py: review_checks.sh over a repo list, one result file per repo.

Usage: org_audit_driver.py --repos FILE --out DIR [--timeout SECS] [--allow-partial]
       org_audit_driver.py --page --out DIR

FILE: one `owner/repo` per line ('#' and blank lines skipped). Per repo: shallow clone then `git fetch --unshallow`
into a fresh mkdtemp dir, then `review_checks.sh --full --full-history` (never --tests, which runs repo
code). Semgrep runs the bundled rules plus the cached p/default snapshot (REVIEW_SEMGREP_REGISTRY=cached: never a download; without a snapshot, one
not-checked row names the pack; REVIEW_SEMGREP_REGISTRY=0 leaves it out). The repo's own .semgrep.yml and .semgrep are removed, and an inherited REVIEW_SEMGREP_CONFIG is ignored.
Output in --out: `<owner>__<repo>-<YYYYMMDD>.json` (the findings array) and `summary-<YYYYMMDD>.tsv`
(repo, status OK|PARTIAL|FAILED, findings, NOT CHECKED tools or the failure reason). A clone or scan failure is a FAILED
row (a review_checks failure appends its last stderr line, 200 chars max), never skipped. A review_checks run killed at --timeout is a PARTIAL row: its findings so far are kept and each unfinished tool
(plus "review_checks" for checks never started) is a not-checked row "timed out"; if its progress file is unreadable every tool `review_checks.sh --list-tools` names counts as timed out. The clone uses --filter=blob:limit=5m;
each history blob it skipped is a git-clone not-checked row in the JSON (one aggregated entry in the summary). Exit 0 = every repo scanned; 1 = any FAILED (also a failed rev-list of skipped blobs); 3 = any PARTIAL and no FAILED, unless --allow-partial (then 0); 2 = usage or an empty list. NOT CHECKED tools do not fail the
run but are listed per repo: they are unchecked surface, not a clean result.
One page over all repositories: every run also writes `PAGE.md` in --out, rendered only from the newest summary-*.tsv
there and its JSON files (same input, same bytes). --page renders it again without a scan (exit 0 written, 2 no usable
summary or not writable). A not-checked row is no finding. Severity comes from the
row or from HIGH, else "No rating". The page holds no message text, so no secret; names and paths are printed as inert code spans.
A missing or unreadable result file makes that repository "not checked". A scanner that is not installed, or a trivy run that only
looked for secrets, is added to the repository's JSON as a not-checked row. A check with nothing to read ("SKIPPED: no ...") is
listed but does not make a repository "checked partly". A scan killed at --timeout is "SCAN CUT OFF".
Private repos: if ORG_AUDIT_TOKEN is set it reaches ONLY the git clone/fetch children, as an `http.extraHeader` Basic
auth header appended to the parent's GIT_CONFIG_COUNT/KEY_n/VALUE_n env at index COUNT (parent entries kept) (never in the URL, argv or .git/config). Every other child
(review_checks and its scanners) runs with ORG_AUDIT_TOKEN, GH_TOKEN, GITHUB_TOKEN removed and no header, and the token
(raw and base64) is masked in any FAILED reason. --out is created (or chmod-ed) 0700.
Self-audit of a tree you own whose bench output corpus is huge (this repo's docs/bench): add `--noise-re '(^|/)(mocks|fixtures|e2e|__mocks__|testdata)/|(^|/)docs/bench/'`
(the default noise ERE plus docs/bench). Never set it for a third-party repo: skipped files are NOT CHECKED, not scanned.
With ORG_AUDIT_TOKEN set the driver also sets REVIEW_OFFLINE=1 for review_checks: dep-currency, the npm/pnpm/pip audit
fallback and govulncheck become not-checked rows "offline" (see review_checks.sh), so no private dependency or module name reaches
a public registry, endoflife.date or the Go vuln DB.
Env: ORG_AUDIT_BASE_URL (default https://github.com) and ORG_AUDIT_REVIEW_CHECKS (script path) exist for tests.
Side effects: network clones; writes only under --out and its own temp dir, which is removed on exit.
Repo-local scanner config (.gitleaks.toml, .gitleaks-allow, .gitleaksignore, .trivyignore, ...) is deleted in the temp clone
before scanning, so a repo cannot allowlist its own findings; history is still scanned in full. Only root-level
files from UNTRUSTED_CFG are stripped: nested or other-named configs and linter configs (ruff, shellcheck) are NOT.
Every tracked symlink is removed too. Children run with stdin closed, no prompts, no host git config, hooks off,
and are killed (whole process group) on --timeout. Two repos mapping to one output name: the later is FAILED.
"""
import argparse, base64, collections, datetime, glob, json, os, re, signal, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
# Repo-root config an untrusted repo could use to allowlist or silence its own findings; review_checks.sh and the
# tools read them from the tree or from HEAD. Removed in the temp clone (history is still scanned in full).
UNTRUSTED_CFG = [".gitleaks.toml", ".gitleaks-allow", ".gitleaksignore", ":(icase).semgrep.yml", ":(icase).semgrep", ".semgrepignore",  # icase: match these names in any letter case
                 ".trivyignore", "trivy.yaml", "osv-scanner.toml", ".checkov.yaml", ".checkov.yml", ".hadolint.yaml",
                 ".hadolint.yml", "zizmor.yml", ".github/zizmor.yml", ".trufflehogignore"]
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/(?!\.{1,2}$)[A-Za-z0-9._-]+$")  # repo may lead with a dot, never be . or ..


# Neutral env for every child: no prompts, no host/system git config, only https/file transports, C locale.
SECRET_ENV = ("ORG_AUDIT_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")
ENV = dict({k: v for k, v in os.environ.items() if k not in SECRET_ENV}, GIT_TERMINAL_PROMPT="0", LC_ALL="C", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
           GIT_ALLOW_PROTOCOL="https:file")
GIT = ["git", "-c", "core.hooksPath=/dev/null"]


def run(cmd, timeout=None, env=None, inp=None):
    """subprocess with stdin closed (or inp), own session, whole process group killed on timeout."""
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE if inp is not None else subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, errors="replace", env=env or ENV, start_new_session=True)
    try:
        out, err = p.communicate(inp, timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        raise
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def timed_out(rcd, timeout, rc_script):
    """Rows for a review_checks run killed at --timeout: its raw findings so far plus a not-checked row per unfinished tool."""
    rows, nc, seen, ok = [], set(), set(), False
    for d in glob.glob(os.path.join(rcd, "review.*")):
        try:
            raw = [l.rstrip("\n").split("\t") for l in open(os.path.join(d, "raw"), errors="replace")]
            # gitleaks, osv-scanner and trivy rows have a hidden sixth column, see add() in review_checks.sh. Equal rows are one, as in a complete run.
            for t in dict.fromkeys(tuple(t[:5]) for t in raw if len(t) in (5, 6)):
                seen.add(t[0])
                rows.append({"file": t[1], "line": int(t[2]) if t[2].isdigit() else 0, "rule": t[3], "message": t[4], "text": f"{t[3]}: {t[4]}", "tool": t[0]})
        except OSError:
            pass
        try:
            st = [l.split(None, 1) for l in open(os.path.join(d, "progress")) if l.strip()]
            nc = {x[1].split()[0] for x in st if x[0] == "start"} - {x[1].split()[0] for x in st if x[0] == "done"}  # "<tool> <epoch>"
            ok = True
        except OSError:
            pass
    msg = f"timed out after {timeout}s, results are partial"
    if not ok:  # fail closed: no readable progress, so no tool counts as finished
        msg += ", progress unreadable so every check counts as timed out"
        nc = seen | set(run(["bash", rc_script, "--list-tools"], timeout=60).stdout.split())  # every tool review_checks can run, from itself
    for t in sorted(nc) + ["review_checks"]:  # the last row covers checks that never started (every check when progress is unreadable)
        rows.append({"file": ".", "line": 0, "rule": "not-checked", "message": msg, "text": f"not-checked: {msg}", "tool": t})
    return rows


def audit(repo, tmp, rc_script, base_url, timeout):
    """Return (findings_json_text, rows, not_checked) or raise RuntimeError(reason)."""
    dest = os.path.join(tmp, "clone")
    url = f"{base_url}/{repo}.git"
    tok = os.environ.get("ORG_AUDIT_TOKEN")
    n = int(ENV.get("GIT_CONFIG_COUNT") or 0)  # keep parent proxy/CA entries, append the header after them
    genv = ENV if not tok else dict(ENV, GIT_CONFIG_COUNT=str(n + 1), **{f"GIT_CONFIG_KEY_{n}": "http.extraHeader",
        f"GIT_CONFIG_VALUE_{n}": "Authorization: Basic " + base64.b64encode(f"x-access-token:{tok}".encode()).decode()})
    for cmd in (GIT + ["clone", "--quiet", "--depth", "1", "--filter=blob:limit=5m", "--", url, dest], GIT + ["-C", dest, "fetch", "--quiet", "--unshallow"]):
        r = run(cmd, timeout=timeout, env=genv)
        if r.returncode and "--unshallow" in cmd and "does not make sense" in r.stderr:
            continue  # already complete (one-commit repo): nothing to unshallow
        if r.returncode:
            raise RuntimeError(f"{'fetch' if '-C' in cmd else 'clone'} failed (exit {r.returncode})")
    # Drop untrusted config and every symlink (a link could make a tool read a host file), commit it in the temp clone.
    r = run(GIT + ["-C", dest, "ls-files", "-s", "-z"], timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"ls-files failed (exit {r.returncode})")
    links = [e.split("\t", 1)[1] for e in r.stdout.split("\0") if e.startswith("120000 ")]
    r = run(GIT + ["-C", dest, "rm", "-rq", "--ignore-unmatch", "--pathspec-from-file=-", "--pathspec-file-nul"],
            timeout=timeout, inp="\0".join(UNTRUSTED_CFG + links) + "\0")
    if r.returncode:
        raise RuntimeError(f"config strip failed (exit {r.returncode})")
    r = run(GIT + ["-C", dest, "diff", "--cached", "--quiet"], timeout=timeout)
    if r.returncode not in (0, 1):
        raise RuntimeError(f"diff --cached failed (exit {r.returncode})")
    if r.returncode == 1:  # something was removed: commit it so reads from HEAD miss it too
        r = run(GIT + ["-C", dest, "-c", "user.name=audit", "-c", "user.email=audit@example.com", "commit", "-qm", "drop repo-local scan config"], timeout=timeout)
        if r.returncode:
            raise RuntimeError(f"config strip commit failed (exit {r.returncode})")
    rcd = os.path.join(tmp, "rc"); os.mkdir(rcd)  # review_checks' temp dir lands here, so a kill leaves its partial rows readable
    env = dict(ENV, TMPDIR=rcd)
    env.pop("REVIEW_SEMGREP_CONFIG", None)  # an org audit runs the same rules on every repo: bundled, plus the cached registry pack
    if env.get("REVIEW_SEMGREP_REGISTRY") != "0":
        env["REVIEW_SEMGREP_REGISTRY"] = "cached"
    if tok:  # private repos: no registry/advisory lookup may carry their dependency or module names off the host
        env["REVIEW_OFFLINE"] = "1"
    partial = False
    try:
        r = run(["bash", rc_script, "--repo", dest, "--full", "--full-history"], env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        partial = True
        r = subprocess.CompletedProcess([], 0, json.dumps(timed_out(rcd, timeout, rc_script)), "")
    last = next((l.strip() for l in reversed(r.stderr.splitlines()) if l.strip()), "")
    why = f": {last.replace(chr(9), ' ')[:200]}" if last else ""
    try:
        rows = json.loads(r.stdout)
        assert isinstance(rows, list)
    except (ValueError, AssertionError):
        raise RuntimeError(f"review_checks gave no JSON (exit {r.returncode}){why}")
    if r.returncode:
        raise RuntimeError(f"review_checks exit {r.returncode}{why}")
    # Blobs the clone filter skipped (listed after the scan, so lazily fetched ones are not reported) are unchecked surface.
    rl = run(GIT + ["-C", dest, "rev-list", "--objects", "--all", "--missing=print"], timeout=timeout)
    if rl.returncode:  # an unreadable listing must not read as "no blob skipped"
        raise RuntimeError(f"rev-list --missing failed (exit {rl.returncode})")
    miss = rl.stdout.split()
    rows += [{"file": o[1:13], "line": 0, "rule": "not-checked", "message": "blob over 5m skipped by the clone filter",
              "text": f"not-checked: blob {o[1:13]} over 5m skipped by the clone filter", "tool": "git-clone"} for o in miss if o.startswith("?")]
    have = {x.get("tool") for x in rows if x.get("rule") == "not-checked"}
    absent = dict.fromkeys(re.findall(r"^review_checks: not run: (\S+) \(not installed\)$", r.stderr, re.M), "not installed")
    if re.search(r"^review_checks: trivy: secret-only", r.stderr, re.M):
        absent["trivy"] = "only the secret scan ran"
    rows += [{"file": ".", "line": 0, "rule": "not-checked", "message": m, "text": f"not-checked: {m}", "tool": t}
             for t, m in absent.items() if t not in have]  # otherwise only stderr names them and the JSON reads as covered
    nc = {m.strip() for m in re.findall(r"NOT CHECKED: ([^\n]*)", r.stderr)}
    nc |= {f"{x.get('tool')} ({x.get('message')})" for x in rows if x.get("rule") == "not-checked" and x.get("tool") not in ("git-clone", "own-files")}  # own-files: Perun's installed files, not a gap
    if n := sum(x.get("tool") == "git-clone" for x in rows):
        nc.add(f"git-clone ({n} blobs over 5m skipped)")
    return json.dumps(rows), rows, sorted(nc), partial


SEVERITIES = ("critical", "high", "medium", "low", "none")
TOP_LIMIT = 50  # places with a critical or high finding listed on the page; the rest are counted
PACK = "p/default registry pack not run"  # review_checks.sh's gap row when only the bundled semgrep rules ran
SEMGREP = {"error": "high", "warning": "medium", "info": "low"}  # semgrep's words, ranked as RK in review_checks.sh does
IDLE = ("SKIPPED: no ", "SKIPPED: --full has no base")  # nothing in this repository for the check to read, see NA in audit_sweep.py
# Rules that review_checks.sh makes only from lines that a check of this repository calls HIGH; the row does not say so.
HIGH = (("route-auth", "missing-auth"), ("sql-policy", "open-write-policy"), ("sql-policy", "definer-dynamic-sql"),
        ("tenant-scope", "unscoped-tenant-list"), ("tenant-scope", "unscoped-tenant-access"))
def severity(row):
    """The rating a tool itself put on this row, "high" for a rule in HIGH, else "none". Never derived from the wording of a message."""
    if (row.get("tool"), row.get("rule")) in HIGH:
        return "high"
    msg = str(row.get("message", ""))
    tags = re.findall(r"\[CWE-\d+, (\w+)\]", msg)  # scanner metadata, see cw() in review_checks.sh
    lead = re.match(r"(\w+): ", msg)  # dependency rows (see dsev()), kics, kube-score, nuclei
    for s in (row.get("severity"), SEMGREP.get(tags[-1], tags[-1]) if tags else None, lead and lead[1]):
        if str(s).lower() in SEVERITIES[:4]:
            return str(s).lower()
    return "none"


def cell(value):
    """Untrusted text as an inert Markdown code span: one line, no link, no new column."""
    t = " ".join("".join(c if c.isprintable() else " " for c in str(value)).split())
    t = t.replace("`", "'").replace("|", "\u00a6")
    return f"`{t[:160] + '...' if len(t) > 160 else t or '?'}`"


def count(n, one, many):
    return f"{n} {one if n == 1 else many}"


def why(messages):
    """Fixed phrases for why a check did not run; the raw reasons stay in the JSON files."""
    said = (("SKIPPED", "found nothing it can read"), (("install:", "not installed"), "not installed"),
            ("off by default", "off by default"), ("timed out", "timed out"),
            ("blob over 5m", "history not read to its end: the clone left out a file over 5 MB"))
    return "; ".join(sorted({next((p for start, p in said if m.startswith(start)), "failed or covered only part") for m in messages}))


def load(out):
    """(date, {repo: entry}) of the newest run in `out`; raises OSError when there is no summary. An entry is
    state "fully"|"partly"|"cut"|"not" plus either `why` (not) or findings, whole (checks that did not run), part ((check, file))
    and idle (checks with nothing to read)."""
    names = sorted(glob.glob(os.path.join(glob.escape(out), "summary-*.tsv")))
    if not names:
        raise OSError(f"no summary-*.tsv in {out}")
    day, repos = os.path.basename(names[-1])[8:-4], {}
    with open(names[-1], errors="replace", newline="") as f:
        head, *lines = f.read().split("\n")
    if not head.startswith("repo\tstatus\t"):
        raise OSError(f"{names[-1]} is not a summary of this script")
    for line in filter(None, lines):
        t = line.split("\t")
        repo, status = t[0], t[1] if len(t) > 1 else ""
        if repo in repos:  # a repeated name is the later, refused entry
            continue
        if status == "FAILED":
            repos[repo] = {"state": "not", "why": t[-1].split(": ")[0]}  # the rest of a reason is tool output
            continue
        try:
            if status not in ("OK", "PARTIAL") or not NAME.match(repo):
                raise ValueError
            with open(os.path.join(out, f"{repo.replace('/', '__')}-{day}.json")) as f:
                rows = json.load(f)
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                raise ValueError
        except (OSError, ValueError, RecursionError):
            repos[repo] = {"state": "not", "why": "result file missing or unreadable"}
            continue
        whole, part, idle, findings, reasons = set(), set(), set(), [], collections.defaultdict(list)
        for r in rows:
            tool, path = str(r.get("tool", "?")), str(r.get("file", ""))
            if r.get("rule") != "not-checked":
                findings.append(r)
                continue
            if tool == "own-files":  # Perun's installed files, not a gap: as in scan()
                continue
            reasons[tool].append(str(r.get("message", "")))
            if reasons[tool][-1].startswith(IDLE):
                idle.add(tool)
            elif tool == "semgrep" and reasons[tool][-1].startswith(PACK):
                part.add((tool, None))  # the bundled rules ran: only registry rules are unchecked
            elif path in ("", ".", "-") or tool == "git-clone":
                whole.add(tool)
            else:
                part.add((tool, path))
        state = "cut" if "review_checks" in whole else "partly" if status == "PARTIAL" or whole or part else "fully"
        repos[repo] = {"state": state, "findings": findings, "whole": whole, "part": part, "idle": idle, "reasons": reasons}
    return day, repos


def render(out):
    """The text of PAGE.md for the run in `out`. Raises OSError without a summary."""
    day, repos = load(out)
    counts, top, missed, reasons = {}, [], collections.Counter(), collections.defaultdict(list)
    for name, e in repos.items():
        if e["state"] == "not":
            continue
        counts[name] = collections.Counter(map(severity, e["findings"]))
        if e["state"] != "cut":  # a cut-off scan has its own line instead of a list of nearly every check
            missed.update(e["whole"] | e["idle"] | {t for t, _ in e["part"]})
            for t, m in e["reasons"].items():
                reasons[t] += m
        for r in e["findings"]:
            if severity(r) in SEVERITIES[:2]:
                line = r.get("line") if isinstance(r.get("line"), int) else 0
                top.append((SEVERITIES.index(severity(r)), name, str(r.get("file", "")), line, str(r.get("rule", ""))))
    places = {}  # (rank, repo, file, line) -> rules: several scanners on one line are one place
    for rank, name, path, line, rule in sorted(top):
        worst = places.setdefault((name, path, line), [rank, set()])
        worst[1].add(rule)
    listed = sorted((rank, name, path, line, sorted(rules)) for (name, path, line), (rank, rules) in places.items())
    state = collections.Counter(e["state"] for e in repos.values())
    unrated = sum(c["none"] for c in counts.values())
    cut = f"{state['cut']} cut off, " if state["cut"] else ""
    page = [f"**{count(len(repos), 'repository', 'repositories')}: {state['fully']} checked fully, {state['partly']} partly, {cut}"
            f"{state['not']} not at all. {count(len(top), 'finding', 'findings')} rated critical or high, "
            f"in {count(len({t[1] for t in top}), 'repository', 'repositories')}.** "
            f"{count(unrated, 'finding has', 'findings have')} no rating.", "",
            "# Repository audit", "", f"Run of {cell(day)}.",
            "A repository is checked partly when at least one check that applies to it did not run. Findings are leads from scanners, not yet verified."]
    head = ["Repository", "State", "Critical", "High", "Medium", "Low", "No rating", "Checks not run"]
    page += ["", "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    words = {"fully": "checked fully", "partly": "checked partly", "cut": "SCAN CUT OFF", "not": "NOT CHECKED"}
    order = sorted(repos, key=lambda n: (-counts.get(n, {}).get("critical", 0), -counts.get(n, {}).get("high", 0), repos[n]["state"] != "not", n))
    for name in order:
        e = repos[name]
        row = [cell(name), words[e["state"]]]
        if e["state"] == "not":
            row += ["-"] * 6
        else:
            row += [str(counts[name][s]) for s in SEVERITIES] + ["unknown" if e["state"] == "cut" else str(len(e["whole"] | {t for t, _ in e["part"]}))]
        page.append("| " + " | ".join(row) + " |")
    page += ["", "## Critical and high findings", ""]
    if top:
        page += ["One row per place; several rules on one line are often one problem.", "",
                 "| Severity | Repository | Rule | Place |", "|---|---|---|---|"]
        page += [f"| {SEVERITIES[s]} | {cell(n)} | {', '.join(map(cell, rules))} | {cell(f'{path}:{line}' if line else path)} |"
                 for s, n, path, line, rules in listed[:TOP_LIMIT]]
        if len(listed) > TOP_LIMIT:
            page += ["", f"{count(len(listed) - TOP_LIMIT, 'more place is', 'more places are')} not shown here; "
                     "all findings are in the JSON file of each repository."]
    else:
        page.append(("No finding is rated critical or high." if counts else "No repository was checked.") +
                    (f" {count(unrated, 'finding has', 'findings have')} no rating and can still matter: see the JSON files." if unrated else ""))
    page += ["", "## What was not checked", ""]
    page += [f"- {cell(n)}: not checked at all ({cell(e['why'])})" for n, e in sorted(repos.items()) if e["state"] == "not"]
    page += [f"- {cell(n)}: scan cut off by the time limit. Checks after that never started, and secrets found before it have no rating. "
             "Scan it again with a higher `--timeout` into another `--out` folder: a run over fewer repositories replaces this page." for n, e in sorted(repos.items()) if e["state"] == "cut"]
    if (state["not"] or state["cut"]) and missed:
        page.append("")
    if missed:
        groups = collections.defaultdict(list)  # checks with the same count and reason share a row, so the table stays short
        for t, n in missed.items():
            groups[-n, why(reasons[t])].append(t)
        page += ["| Checks that did not run, fully or on some files | Repositories | Why |", "|---|---|---|"]
        page += [f"| {', '.join(map(cell, sorted(t)))} | {-n} | {reason} |" for (n, reason), t in sorted(groups.items())]
    if not missed and not state["not"] and not state["cut"]:
        page.append("Every check that applied ran.")
    return "\n".join(page) + "\n"


def write_page(out):
    """Write `out`/PAGE.md. True on success; an error is one stderr line, never a traceback or a new scan exit code."""
    try:
        text = render(out)
        with open(os.path.join(out, "PAGE.md"), "w", encoding="utf-8") as f:
            f.write(text)
        return True
    except OSError as e:
        print(f"org_audit_driver: page not written: {e}", file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos", help="file with one owner/repo per line (required unless --page)")
    ap.add_argument("--out", required=True, help="folder for the result files and PAGE.md")
    ap.add_argument("--page", action="store_true", help="only write PAGE.md again from the files in --out; no scan")
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--allow-partial", action="store_true", help="exit 0 even when a repo is PARTIAL (timed out)")
    ap.add_argument("--noise-re", help="ERE of paths the code scanners and the jq check skip in the --full scan (replaces REVIEW_NOISE_RE's default; skipped files are NOT CHECKED rows); set only for a tree you own, e.g. its bench output corpus")
    a = ap.parse_args()
    if a.page:
        return 0 if write_page(a.out) else 2
    if not a.repos:
        ap.error("--repos is required unless --page is given")
    if a.noise_re is not None:
        ENV["REVIEW_NOISE_RE"] = a.noise_re
    try:
        names = [l.strip() for l in open(a.repos) if l.strip() and not l.lstrip().startswith("#")]
    except OSError as e:
        print(f"org_audit_driver: {e}", file=sys.stderr)
        return 2
    if not names:
        print("org_audit_driver: empty repo list", file=sys.stderr)
        return 2
    os.makedirs(a.out, mode=0o700, exist_ok=True)
    os.chmod(a.out, 0o700)
    day = datetime.date.today().strftime("%Y%m%d")
    rc_script = os.environ.get("ORG_AUDIT_REVIEW_CHECKS") or os.path.join(HERE, "review_checks.sh")
    base_url = os.environ.get("ORG_AUDIT_BASE_URL", "https://github.com").rstrip("/")
    lines, failed, partial, seen = [], 0, 0, set()
    for repo in names:
        try:
            if not NAME.match(repo):
                raise RuntimeError("bad repo name (want owner/repo)")
            fn = f"{repo.replace('/', '__')}-{day}.json"
            if fn.lower() in seen:
                raise RuntimeError("output name collision with an earlier repo")
            seen.add(fn.lower())
            with tempfile.TemporaryDirectory(prefix="org-audit-", ignore_cleanup_errors=True) as tmp:  # own mkdtemp dir, removed on exit; a killed scan's stray writer must not turn PARTIAL into FAILED
                text, rows, nc, part = audit(repo, tmp, rc_script, base_url, a.timeout)
            with open(os.path.join(a.out, fn), "w") as f:
                f.write(text)
            partial += bool(part)
            lines.append(f"{repo}\t{'PARTIAL' if part else 'OK'}\t{sum(r.get('rule') != 'not-checked' for r in rows)}\t" + ("; ".join(nc) or "-"))
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as e:
            failed += 1
            msg = str(e).replace(chr(9), ' ').replace(chr(10), ' ')
            tok = os.environ.get("ORG_AUDIT_TOKEN")
            for secret in (tok, tok and base64.b64encode(f"x-access-token:{tok}".encode()).decode()):
                msg = msg.replace(secret, "***") if secret else msg
            lines.append(f"{repo}\tFAILED\t-\t{msg}")
    out = "repo\tstatus\tfindings\tnot_checked_or_reason\n" + "\n".join(lines) + "\n"
    with open(os.path.join(a.out, f"summary-{day}.tsv"), "w") as f:
        f.write(out)
    sys.stdout.write(out)
    write_page(a.out)
    return 1 if failed else 3 if partial and not a.allow_partial else 0


if __name__ == "__main__":
    sys.exit(main())
