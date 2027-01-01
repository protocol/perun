#!/usr/bin/env python3
"""Public, repeatable security benchmark of the deterministic check tool (review_checks.sh).

  public_bench.py fetch NAME --into DIR          clone the pinned commit into DIR/NAME and verify it
  public_bench.py run NAME --dir DIR --out OUT   review_checks.sh --full as a user gets it, no network, no model
  public_bench.py score NAME --dir DIR --out OUT [--pages DIR]   OUT/result.json, and NAME.json + NAME.md in --pages
  public_bench.py check A B                      exit 1 unless OUT folders A and B hold the same numbers

The test case is the unit. A row counts for a case when it sits in that case's source file and names the case's CWE:
right if the case is a real weakness, wrong if not; a real case with no such row is missed. Rows that name another CWE,
or none, are counted apart and never as right or wrong. A lead (message starts "lead:") is not a finding: a case only
leads point at is not flagged, and is counted under "lead_only". No page and no number is written when an analyzer the
corpus needs did not run in full. The corpora are GPL: they stay outside this repository, and
the results hold numbers only, no corpus text and no test names. Nothing of a corpus is built or run.
Side effects: `fetch` uses the network (git); `run` and `score` write below OUT and --pages only.
"""
import argparse, csv, datetime, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".claude/skills/deep-code-review"
HUB = SKILL / "scripts/review_checks.sh"
CORPORA = {
    "BenchmarkPython": {"url": "https://github.com/OWASP-Benchmark/BenchmarkPython",
                        "commit": "f1291485808b66e20ddb6b01b10dc71b3df8c8ba", "licence": "GPL-3.0",
                        "truth": "expectedresults-0.1.csv", "format": "OWASP Benchmark CSV: test name, category, real, CWE"},
    "BenchmarkJava": {"url": "https://github.com/OWASP-Benchmark/BenchmarkJava",
                      "commit": "86d670ff5ef683a73ba81926c7ba69412e77d364", "licence": "GPL-2.0",
                      "truth": "expectedresults-1.2.csv", "format": "OWASP Benchmark CSV: test name, category, real, CWE"},
}
NEEDS = {"BenchmarkPython": ("semgrep", "bandit", "ruff-security")}  # without one of these the numbers are not the tool's; others need Semgrep
TOOLS = ("semgrep", "opengrep", "bandit", "ruff", "gosec", "codeql", "gitleaks", "trufflehog", "trivy", "osv-scanner")
SECRET_TOOLS = ("gitleaks", "gitleaks-history", "trufflehog", "detect-secrets")


def die(msg):
    sys.exit(f"public_bench: {msg}")


def git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if p.returncode:
        die(f"git {args[0]} failed: {p.stderr.strip()[-300:]}")
    return p.stdout.strip()


def public(text):
    """A check-tool message without this machine's home folder or a corpus test name: both stay out of published files."""
    return re.sub(r"BenchmarkTest\d+", "<case>", text.replace(str(Path.home()), "~"))


def pinned(name, repo):
    """Die unless repo is the pinned commit with no change and no extra file."""
    head = git(repo, "rev-parse", "HEAD")
    if head != CORPORA[name]["commit"]:
        die(f"{repo} is at {head}, not at the pinned commit {CORPORA[name]['commit']}")
    if git(repo, "status", "--porcelain"):
        die(f"{repo} differs from the pinned commit (changed or extra files)")


def fetch(name, into):
    """Clone NAME's pinned commit into the new folder INTO/NAME (network) and verify it; dies if the folder exists."""
    dest = Path(into) / name
    if dest.exists():
        die(f"{dest} exists already")
    dest.mkdir(parents=True)
    git(dest, "init", "-q")
    git(dest, "fetch", "-q", "--depth", "1", CORPORA[name]["url"], CORPORA[name]["commit"])
    git(dest, "checkout", "-q", "FETCH_HEAD")
    pinned(name, dest)
    print(dest)


def version(tool):
    """The tool's own version line; "not installed" when it is absent. HOME is a throwaway folder (semgrep logs there)."""
    if not shutil.which(tool):
        return "not installed"
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, HOME=home, SEMGREP_SEND_METRICS="off", SEMGREP_ENABLE_VERSION_CHECK="0",
                   TRIVY_DISABLE_TELEMETRY="true")
        try:
            p = subprocess.run([tool, "version" if tool in ("gitleaks", "codeql") else "--version"], env=env,
                               capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return "unknown"
    lines = [x.strip() for x in (p.stdout + p.stderr).splitlines() if re.search(r"\d+\.\d+", x)]
    return lines[0] if p.returncode == 0 and lines else "unknown"


def run(name, repo, out, timeout):
    """Scan the pinned, unchanged checkout; write rows.json, hub.log and meta.json into OUT. Dies if the tool stops early."""
    pinned(name, repo)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    # no operator setting reaches the scan; REVIEW_OFFLINE=1: the provisioned rule snapshot or nothing, never the registry
    env = {k: v for k, v in os.environ.items() if not k.startswith("REVIEW_")}
    env.update(REVIEW_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1")
    cmd = ["bash", str(HUB), "--repo", str(Path(repo).resolve()), "--full"]
    cmd += ["--timeout", str(timeout)] if timeout else []
    p = subprocess.run(cmd, env=env, capture_output=True, text=True)
    (out / "hub.log").write_text(p.stderr)
    (out / "rows.json").write_text(p.stdout)
    if p.returncode:
        die(f"the check tool exited {p.returncode}, see {out / 'hub.log'}")
    snap = subprocess.run(["bash", str(SKILL / "scripts/provision_tools.sh"), "--cache", "semgrep"],
                          env=env, capture_output=True, text=True).stdout.strip()
    ran = re.search(r"analyzers ran: ([^;\n]*)", p.stderr)
    meta = {"date": datetime.date.today().isoformat(), "check_tool_version": (SKILL / "VERSION").read_text().strip(),
            "check_tool_commit": git(ROOT, "rev-parse", "HEAD"), "arguments": ["--full"], "timeout": timeout,
            "analyzers_ran": public(ran[1]) if ran else "not reported",
            "semgrep_pack_sha256": hashlib.sha256(Path(snap).read_bytes()).hexdigest() if snap else "no snapshot",
            "tools": {t: version(t) for t in TOOLS}}
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")


def counts(flagged, real):
    """right, wrong, missed and precision (None with nothing flagged) for two sets of case names."""
    right, wrong = len(flagged & real), len(flagged - real)
    return {"right": right, "wrong": wrong, "missed": len(real - flagged),
            "precision": round(right / (right + wrong), 3) if right + wrong else None}


def numbers(truth, rows):
    """truth: {case: (real, cwe)}; rows: the check tool's JSON rows. Returns every count, deterministic for one input."""
    bandit_cwe = {r["rule"]: m[1] for r in rows if r["tool"] == "bandit"
                  and (m := re.search(r"\[CWE-(\d+)[],]", r["message"]))}
    rules, other, tiers, per_case = {}, {}, {"corroborated": set(), "single": set()}, set()
    not_checked, outside, led = set(), 0, set()
    for r in rows:
        if r["tool"] == "not-checked" or r["rule"] == "not-checked":
            not_checked.add(public(f"{r['tool']}: {r['message']}" if r["tool"] != "not-checked" else r["message"]))
            continue
        path = Path(r["file"])
        if path.suffix not in (".py", ".java") or path.stem not in truth:
            outside += 1
            continue
        case, want = path.stem, truth[path.stem][1]
        names = [(r["tool"], r["rule"])] + [(a["tool"], a["rule"]) for a in r.get("also", []) if isinstance(a, dict)]
        cwes = set(re.findall(r"\[CWE-(\d+)[],]", r["message"]))
        if r["tool"] in SECRET_TOOLS:
            cwes.add("798")
        if not cwes:  # ruff's S rules are bandit's B rules and carry no CWE of their own
            cwes = {bandit_cwe["B" + x[1:]] for t, x in names if t == "ruff-security" and "B" + x[1:] in bandit_cwe}
        match = want in cwes
        if r["message"].startswith("lead: "):
            if match:
                led.add(case)
            continue
        for tool, rule in names:
            key = f"{tool}:{rule}"
            if match:
                rules.setdefault(key, {}).setdefault(want, set()).add(case)
            else:
                other.setdefault(key, set()).add(case)
        if match:
            per_case.add(case)
            if r.get("tier") == "corroborated":
                tiers["corroborated"].add(case)
    tiers["single"] = per_case - tiers["corroborated"]
    real = {c for c, (is_real, _) in truth.items() if is_real}
    cwes = sorted({w for _, w in truth.values()}, key=int)
    per_cwe = {}
    for w in cwes:
        cases = {c for c, v in truth.items() if v[1] == w}
        per_cwe[w] = {"cases": len(cases), "real": len(cases & real), **counts(per_case & cases, real & cases)}
    per_rule = {}
    for key, by_cwe in sorted(rules.items()):
        flagged = set().union(*by_cwe.values())
        per_rule[key] = {"cwe": sorted(by_cwe, key=int),
                         **counts(flagged, {c for c in real if truth[c][1] in by_cwe})}
    only = led - per_case
    return {"cases": len(truth), "real": len(real), "overall": counts(per_case, real),
            "lead_only": {"right": len(only & real), "wrong": len(only - real)},
            "tiers": {k: counts(v, real) for k, v in tiers.items()}, "per_cwe": per_cwe, "per_rule": per_rule,
            "other_class_cases_per_rule": {k: len(v) for k, v in sorted(other.items())},
            "rows": len(rows), "rows_outside_test_cases": outside, "not_checked": sorted(not_checked)}


def truth_of(path):
    """Read the answer CSV into {case: (real, cwe)}; comment lines are skipped."""
    with open(path, newline="") as f:
        return {r[0].strip(): (r[2].strip() == "true", r[3].strip())
                for r in csv.reader(f) if r and not r[0].startswith("#")}


def worst(per_rule, least=5):
    """Rules with at least `least` scored cases, lowest precision first, then most wrong."""
    scored = [(k, v) for k, v in per_rule.items() if v["right"] + v["wrong"] >= least]
    return sorted(scored, key=lambda kv: (kv[1]["precision"], -kv[1]["wrong"], kv[0]))[:10]


def page(name, result):
    """The short Markdown page for one result: numbers only, no corpus text."""
    n, m, c = result["numbers"], result["meta"], CORPORA[name]
    row = lambda label, v: f"| {label} | {v['right']} | {v['wrong']} | {v['missed']} | {'-' if v['precision'] is None else v['precision']} |"
    head = lambda first: [f"| {first} | right | wrong | missed | precision |", "|---|---|---|---|---|"]
    found = ", ".join(f"{t} ({v})" for t, v in m["tools"].items() if v != "not installed")
    missing = ", ".join(t for t, v in m["tools"].items() if v == "not installed") or "none"
    least = worst(n["per_rule"])
    off = sorted(n["other_class_cases_per_rule"].items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    lines = [
        f"# Public benchmark: {name}", "",
        "Numbers are written by `scripts/public_bench.py` only; do not edit them by hand.", "",
        f"- Corpus: {c['url']} at `{c['commit']}` ({c['licence']}; its files are not copied here)",
        f"- Check tool: review_checks.sh {m['check_tool_version']} at `{m['check_tool_commit']}`, `--full`, no network, no model; run on {m['date']}",
        f"- Analyzers the run reports as ran: {m['analyzers_ran']}",
        f"- Semgrep rule pack snapshot, sha256: `{m['semgrep_pack_sha256']}`",
        f"- Tools installed on the machine (installed is not the same as used): {found}. Not installed: {missing}.",
        "- A case counts as flagged only when a row in its file names the case's CWE: right = real weakness, wrong = safe case, missed = real and not flagged.",
        "", f"## Result: {n['cases']} cases, {n['real']} real ({round(n['real'] / n['cases'], 3)}, the precision of flagging every case)", "",
        *head("tier"), row("all", n["overall"]), *[row(k, v) for k, v in n["tiers"].items()],
        "", f"Cases only a lead points at (not a finding, not in the table): {n['lead_only']['right']} real, {n['lead_only']['wrong']} safe.",
        "", "## Per CWE", "", *head("CWE (real/cases)"),
        *[row(f"{w} ({v['real']}/{v['cases']})", v) for w, v in n["per_cwe"].items()],
        "", "## Least precise rules (at least 5 scored cases, at most ten)", "", *head("rule"),
        *[row(f"`{k}`", v) for k, v in least],
        "", "## Rules with the most cases under another or no CWE (not scored)", "",
        "| rule | cases |", "|---|---|", *[f"| `{k}` | {v} |" for k, v in off],
        "", "## Not checked in this run", "",
        *([f"- {x[:300]}" for x in n["not_checked"]] or ["- nothing reported"]),
        "", "## Run it again", "", "```bash",
        f"python3 scripts/public_bench.py fetch {name} --into \"$DIR\"",
        f"python3 scripts/public_bench.py run {name} --dir \"$DIR/{name}\" --out \"$OUT\"",
        f"python3 scripts/public_bench.py score {name} --dir \"$DIR/{name}\" --out \"$OUT\"",
        "```", ""]
    return "\n".join(lines)


def score(name, repo, out, pages):
    """Score OUT/rows.json against the corpus answers; write OUT/result.json and, with PAGES, NAME.json and NAME.md."""
    pinned(name, repo)
    out = Path(out)
    meta = json.loads((out / "meta.json").read_text())
    # "semgrep(errors)" and "semgrep(bundled-only)" are a part run; "(degraded: ...)" after a space is a slow full one
    ran = {x.split(" ")[0] for x in meta["analyzers_ran"].split(", ")}
    if gone := [t for t in NEEDS.get(name, ("semgrep",)) if t not in ran]:
        die(f"nothing written: {', '.join(gone)} did not run in full, see {out / 'hub.log'}")
    result = {"corpus": {"name": name, **CORPORA[name]}, "meta": meta,
              "numbers": numbers(truth_of(Path(repo) / CORPORA[name]["truth"]),
                                 json.loads((out / "rows.json").read_text()))}
    text = json.dumps(result, indent=1) + "\n"
    (out / "result.json").write_text(text)
    if pages:
        Path(pages).mkdir(parents=True, exist_ok=True)
        (Path(pages) / f"{name}.json").write_text(text)
        (Path(pages) / f"{name}.md").write_text(page(name, result))
    print(json.dumps({"overall": result["numbers"]["overall"], "tiers": result["numbers"]["tiers"]}))


def check(a, b):
    """Return 0 when result folders A and B agree on corpus, versions and every number (the date is ignored), else 1."""
    x, y = (json.loads((Path(d) / "result.json").read_text()) for d in (a, b))
    diff = [f"corpus.{k}" for k in x["corpus"] if x["corpus"][k] != y["corpus"].get(k)]
    diff += [f"meta.{k}" for k in x["meta"] if k != "date" and x["meta"][k] != y["meta"].get(k)]
    diff += [f"numbers.{k}" for k in x["numbers"] if x["numbers"][k] != y["numbers"].get(k)]
    print("differs: " + ", ".join(diff) if diff else "same numbers")
    return int(bool(diff))


def main(argv=None):
    """Command line entry; returns the exit code."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("fetch", "run", "score"):
        s = sub.add_parser(cmd)
        s.add_argument("name", choices=sorted(CORPORA))
        if cmd == "fetch":
            s.add_argument("--into", required=True)
            continue
        s.add_argument("--dir", required=True)
        s.add_argument("--out", required=True)
        if cmd == "run":
            s.add_argument("--timeout", type=int, help="passed to review_checks.sh (default: its own)")
        else:
            s.add_argument("--pages")
    s = sub.add_parser("check")
    s.add_argument("a")
    s.add_argument("b")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        fetch(a.name, a.into)
    elif a.cmd == "run":
        run(a.name, a.dir, a.out, a.timeout)
    elif a.cmd == "score":
        score(a.name, a.dir, a.out, a.pages)
    else:
        return check(a.a, a.b)
    return 0


if __name__ == "__main__":
    sys.exit(main())
