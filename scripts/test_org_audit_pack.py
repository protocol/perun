#!/usr/bin/env python3
"""Tests: which semgrep configs run in an org audit (org_audit_driver.py), an offline run and an online run.

The real review_checks.sh and driver run against local file:// repos with a stub semgrep that writes down the arguments of each
call; the cases assert on those calls, never on seconds. DCR_CACHE_ROOT stands in for the user cache, warm or empty.
Org and offline runs use the cached p/default snapshot or name it in one not-checked row and never ask the registry; an online
run without a snapshot still asks for p/default; the audited repository's own semgrep rules never run in an org audit.
The one pack rule left out as noise is pinned here by id.
No network; every name is fictional."""
import glob, json, os, subprocess, sys, tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review")
DRIVER, RC = os.path.join(ROOT, "scripts", "org_audit_driver.py"), os.path.join(ROOT, "scripts", "review_checks.sh")
STUB = """#!/usr/bin/env bash
case $1 in --version) echo 1.0.0; exit 0 ;; esac
echo "$*" >>%s
echo '%s'
"""
G = ["git", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com"]
N = [0]
NOISY = "javascript.lang.security.audit.unsafe-formatstring.unsafe-formatstring"  # pack rule whose rows are dropped


def check(ok, msg):
    N[0] += 1
    if not ok:
        sys.exit("FAIL: " + msg)


def sh(*c, **kw):
    return subprocess.run(c, capture_output=True, text=True, **kw)


def repo(path, files):
    sh("git", "init", "-q", path)
    for name, body in files.items():
        os.makedirs(os.path.dirname(os.path.join(path, name)), exist_ok=True)
        with open(os.path.join(path, name), "w") as f:
            f.write(body)
    sh(*G, "-C", path, "add", "-A"), sh(*G, "-C", path, "commit", "-qm", "c")


def main():
    with tempfile.TemporaryDirectory() as t:
        log, stubdir, cold, warm = (os.path.join(t, n) for n in ("calls", "bin", "cold", "warm"))
        pack = os.path.join(warm, "dcr-tools", "semgrep", "p-default.yml")
        os.makedirs(stubdir), os.makedirs(os.path.dirname(pack))
        with open(pack, "w") as f:
            f.write("rules:\n- id: cached.rule\n")
        hits = [{"path": "a.py", "start": {"line": 1}, "check_id": i, "extra": {"message": "m"}} for i in (NOISY, "kept.rule")]
        with open(os.path.join(stubdir, "semgrep"), "w") as f:
            f.write(STUB % (log, json.dumps({"results": hits, "errors": [], "paths": {"scanned": ["a.py"]}})))
        os.chmod(os.path.join(stubdir, "semgrep"), 0o755)
        own = "rules:\n- id: own.rule\n  pattern: x\n  message: m\n  languages: [python]\n  severity: INFO\n"
        repo(os.path.join(t, "src"), {"a.py": "x = 1\n", ".semgrep.yml": own, ".Semgrep/more.yml": own})
        sh("git", "clone", "-q", "--bare", os.path.join(t, "src"), os.path.join(t, "acme", "widgets.git"))
        local = os.path.join(t, "local")
        repo(local, {"a.py": "x = 1\n"})
        base = {k: v for k, v in os.environ.items() if not k.startswith(("REVIEW_", "ORG_AUDIT_"))}
        base.update(PATH=stubdir + os.pathsep + base["PATH"], PERUN_HEAVY_DIR=os.path.join(t, "heavy"), REVIEW_LEASE_WAIT="0", DCR_USER_BIN="")

        def calls(cache, org, **extra):
            """Run one audit (org: through the driver) and return (semgrep argument lines, semgrep not-checked messages)."""
            if os.path.exists(log):
                os.remove(log)
            env = dict(base, DCR_CACHE_ROOT=cache, **extra)
            if org:
                out = tempfile.mkdtemp(dir=t)
                lst = os.path.join(out, "repos.txt")
                with open(lst, "w") as f:
                    f.write("acme/widgets\n")
                r = sh(sys.executable, DRIVER, "--repos", lst, "--out", out, env=dict(env, ORG_AUDIT_BASE_URL="file://" + t))
                got = glob.glob(out + "/acme__widgets-*.json")
                check(len(got) == 1, f"no result file: {r.stdout} {r.stderr}")
                with open(got[0]) as f:
                    rows = json.load(f)
            else:
                r = sh("bash", RC, "--repo", local, "--full", env=env)
                rows = json.loads(r.stdout)
            seen = []
            if os.path.exists(log):
                with open(log) as f:
                    seen = f.read().splitlines()
            check(bool(seen), f"semgrep was not called: {r.stderr[-600:]}")
            rules = {x["rule"] for x in rows if x["tool"] == "semgrep"}
            check("kept.rule" in rules and NOISY not in rules, f"pack rows: want kept.rule and not the noisy rule: {sorted(rules)}")
            return seen, [x["message"] for x in rows if x["tool"] == "semgrep" and x["rule"] == "not-checked"]

        def bundled(seen):
            return all("templates/semgrep-taint" in c for c in seen)

        for label, org, extra in (("org", True, {}), ("offline", False, {"REVIEW_OFFLINE": "1"})):
            seen, nc = calls(warm, org, **extra)
            check(bundled(seen) and all("--config " + pack in c for c in seen), f"{label}, cache present: bundled and cached pack: {seen}")
            check(not any("p/default " in c for c in seen) and not nc, f"{label}, cache present: registry or a not-checked row: {nc}")
            seen, nc = calls(cold, org, **extra)
            check(bundled(seen) and not any("p/default" in c or "p-default" in c for c in seen), f"{label}, no cache: no pack, no registry: {seen}")
            check(len(nc) == 1 and "p/default" in nc[0], f"{label}, no cache: want one not-checked row naming the pack: {nc}")
        seen, nc = calls(cold, False)
        check(bundled(seen) and any("--config p/default " in c for c in seen) and not nc, f"online, no cache: registry asked: {seen} {nc}")
        seen, nc = calls(warm, True, REVIEW_SEMGREP_CONFIG=os.path.join(t, "src", ".semgrep.yml"))
        check(bundled(seen) and not any("--config .semgrep" in c.lower() or "/.semgrep.yml" in c for c in seen), f"org: the repository's rules ran: {seen}")
        seen, nc = calls(warm, True, REVIEW_SEMGREP_REGISTRY="0")
        check(bundled(seen) and not any("p-default" in c or "p/default" in c for c in seen) and nc == ["p/default registry pack not run: switched off (REVIEW_SEMGREP_REGISTRY=0)"], f"org, pack switched off: {seen} {nc}")
    print(f"OK {N[0]} checks")


if __name__ == "__main__":
    main()
