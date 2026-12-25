#!/usr/bin/env python3
"""Seeded regression cases (vuln, clean twin, mutant) for classes that had a mapped detector but no seed.

Cases come from CASES below plus every bench/class-seeds/cases.d/*.json (see its README.md), so a seed lane adds
a case without editing Python. Fixtures live in bench/class-seeds/{vuln,clean,mutant}/<seed> (a file or a directory)
or are assembled at test time by bench/class-seeds/builders/<name>.py (build(dst, kind)), so a fake secret never sits
in the repo as a literal. A case records what the mapped detector actually did when its seeds were first run:
expect = [vuln_hit, mutant_hit], True = fires, False = honest expected miss (a known gap, not a pass). The clean
twin must never fire. A missing tool, or a pin_only seed on a tool version CI does not pin, is an explicit SKIP,
counted and never a pass; a run where no seed ran fails, and
under REQUIRE_SEMGREP=1 (CI's real-hub job, every tool installed) any SKIP fails. If a detector starts catching
an expected miss, this test fails so the entry gets flipped on purpose. Fictional data only. No rule is edited here."""
import concurrent.futures, csv, glob, importlib.util, io, json, os, re, shutil, subprocess, sys, tempfile, threading

sys.dont_write_bytecode = True  # builders import from the repo: leave no __pycache__
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEDS = os.path.join(ROOT, "bench", "class-seeds")
SKILL = os.path.join(ROOT, ".claude", "skills")
SEMGREP_DIR = os.path.join(SKILL, "deep-code-review", "templates", "semgrep-taint")
HUB = os.path.join(SKILL, "deep-code-review", "scripts", "review_checks.sh")
OSC = os.path.join(SKILL, "product-output-safety", "scripts", "output_safety_check.py")
GIT = ["git", "-c", "user.name=seed", "-c", "user.email=seed@example.com", "-c", "commit.gpgsign=false"]
LOG = threading.local()  # per-worker line buffer: a runner's own output joins its case's lines, so the log stays in case order
SKIPPED = None  # a runner returns this when its tool did not run: counted as skipped, never a pass


def semgrep(path, c):
    """True when a bundled perun rule whose check_id contains c["rule"] fires. Whole semgrep-taint/ dir, cwd = the
    seed's parent, target = its basename (file or dir) for every case. HOME is redirected: semgrep writes ~/.semgrep.
    A non-zero exit or any semgrep error raises, so an expect-False case cannot pass on a run that scanned nothing."""
    if not shutil.which("semgrep"):
        return SKIPPED
    with tempfile.TemporaryDirectory() as home:
        env = {**os.environ, "HOME": home, "SEMGREP_LOG_FILE": home + "/sg.log", "SEMGREP_SETTINGS_FILE": home + "/sg.yml"}
        cmd = ["semgrep", "--metrics=off", "--disable-version-check", "--json", "--quiet", "--config", SEMGREP_DIR, "--", os.path.basename(path)]
        r = subprocess.run(cmd, cwd=os.path.dirname(path), capture_output=True, text=True, env=env)
    out = json.loads(r.stdout)
    assert r.returncode == 0 and not out["errors"], (path, r.returncode, out["errors"])  # a broken run is never a miss
    return any(c.get("rule", "") in x["check_id"] for x in out["results"])


def hub(path, c):
    """True when review_checks.sh, run on a fresh git repo holding only the seed at its root, emits a row from tool
    c["tool"][4:] (whose rule contains c["rule"]). diff mode against an empty base commit (a seed with its own .git runs --full); c["flags"]
    adds review_checks.sh flags (e.g. --history). SKIPPED when the tool's only rows are not-checked or stderr lists it,
    or the binary c["needs"] names (a tool such as gitleaks-history runs the gitleaks binary), under "skipped (not installed)". A seed with its own .git (a builder's history) is used as is."""
    name = c["tool"][4:]
    with tempfile.TemporaryDirectory() as t:
        repo, home = os.path.join(t, "repo"), os.path.join(t, "home")
        os.mkdir(home)
        if os.path.isdir(path):
            shutil.copytree(path, repo, symlinks=True)
        else:
            os.mkdir(repo)
            shutil.copy(path, repo)
        # a plain seed: empty base commit, then the seed, diff mode (fast). A builder's own repo: --full (its history may be the point).
        base = ["--full"]
        if not os.path.isdir(os.path.join(repo, ".git")):
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "base"], cwd=repo, check=True)
            base = ["--base", "HEAD~1"]
        if subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout.strip():
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
            subprocess.run(GIT + ["commit", "-qm", "seed"], cwd=repo, check=True)
        env = {**os.environ, "HOME": home, "REVIEW_SEMGREP_REGISTRY": "0", "CI": "true"}
        r = subprocess.run(["bash", HUB, *base, *c.get("flags", [])], cwd=repo, capture_output=True, text=True, env=env)
    assert r.returncode == 0, (path, r.returncode, r.stderr[-300:])  # a stopped run prints its finished rows as valid JSON
    rows = json.loads(r.stdout)  # a crash or non-JSON output raises: broken run, never a pass
    mine = [x for x in rows if x["tool"] == name]
    hits = [x for x in mine if x["rule"] != "not-checked" and c.get("rule", "") in x["rule"]]
    skipped = re.search(r"skipped \(not installed\): ([^\n]*)", r.stderr)
    absent = skipped.group(1).split(", ") if skipped else []
    if not hits and (any(x["rule"] == "not-checked" for x in mine) or name in absent or c.get("needs") in absent):
        return SKIPPED
    return bool(hits)


def osc(path, c):
    """True when output_safety_check.py exits 1 (a FAIL); exit 0 is clean, anything else is a broken run."""
    rc = subprocess.run([sys.executable, "-I", OSC, path], capture_output=True, text=True).returncode
    assert rc in (0, 1), (path, rc)
    return rc == 1


def cppcheck(path, c):
    """True when cppcheck (warning checks on, template prints ids to stderr) reports an id containing c["rule"], so a
    finding of another class in the same seed (2.22's nullPointerOutOfMemory, uninitdata) is not a hit. SKIPPED when
    not installed, or when the seed kind is in c["pin_only"] and the host cppcheck is not the version ci.yml pins;
    the SKIP note then names both versions. A vuln or mutant miss prints the ids cppcheck did report, one line."""
    if not shutil.which("cppcheck"):
        return SKIPPED
    kind = os.path.basename(os.path.dirname(path))
    if kind in c.get("pin_only", ()):
        pin = re.search(r"cppcheck_([\d.]+)-", open(os.path.join(ROOT, ".github", "workflows", "ci.yml")).read()).group(1)
        host = subprocess.run(["cppcheck", "--version"], capture_output=True, text=True).stdout.split()[-1]
        if host != pin:
            c["why"] = f"the {kind} seed counts only on CI's pinned cppcheck {pin}; this host has cppcheck {host}"
            return SKIPPED
    ids = subprocess.run(["cppcheck", "--quiet", "--enable=warning", "--template={id}", path], capture_output=True, text=True).stderr.split()
    hit = any(c["rule"] in i for i in ids)
    if not hit and kind != "clean":
        LOG.lines.append(f"cppcheck reported for {kind}/{os.path.basename(path)}: {' '.join(sorted(set(ids))) or 'no ids'}")
    return hit


def flawfinder(path, c):
    """True when flawfinder names the function c["rule"] in the seed (CSV column Name; default minimum level). SKIPPED when
    not installed. flawfinder goes by the call's name, so this says nothing about whether a length was checked."""
    if not shutil.which("flawfinder"):
        return SKIPPED
    r = subprocess.run(["flawfinder", "--csv", path], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.startswith("File,") and os.path.isfile(path), (path, r.returncode, r.stderr[-300:])
    return any(x["Name"] == c["rule"] for x in csv.DictReader(io.StringIO(r.stdout)))


GUARD = os.path.join(SKILL, "agentic-delivery", "scripts", "destructive_guard.py")


def guard(path, c):
    """True when destructive_guard.py (tool kind `hook:destructive_guard`) blocks the seed: the seed file is a JSON
    PreToolUse payload piped to its stdin, never run. Exit 2 = block, 0 = allow, anything else is a broken run."""
    rc = subprocess.run([sys.executable, "-I", GUARD], stdin=open(path), capture_output=True, text=True).returncode
    assert rc in (0, 2), (path, rc)
    return rc == 2


RUNNERS = {"semgrep": semgrep, "output_safety_check": osc, "cppcheck": cppcheck, "flawfinder": flawfinder, "hook:destructive_guard": guard}


def build(name, dst, kind):
    """Run bench/class-seeds/builders/<name>.py build(dst, kind) so a fixture is assembled at test time."""
    spec = importlib.util.spec_from_file_location("seed_builder_" + name, os.path.join(SEEDS, "builders", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.build(dst, kind)


NOTE_C = "vuln and mutant fire on cppcheck 2.22.0; the run on CI's pinned version is not verifiable on this host"


def case(cls, seed, tool, rule, expect, why=""):
    return {"class": cls, "seed": seed, "tool": tool, "rule": rule, "expect": expect, "why": why}


CASES = [
    case("CWE-416", "cwe416.c", "cppcheck", "deallocuse", [True, True], NOTE_C),
    case("CWE-125", "cwe125.c", "cppcheck", "arrayIndexOutOfBounds", [True, True], NOTE_C),
    case("CWE-476", "cwe476.c", "cppcheck", "nullPointer", [True, True], NOTE_C),
    case("CWE-20", "cwe20.js", "semgrep", "perun.js.unvalidated-size-or-qty", [True, True], "observed with the whole semgrep-taint/ dir: the rule fires on vuln and mutant; the earlier miss came from loading only js/py/defaults.yml"),
    case("CWE-200", "cwe200.py", "semgrep", "perun.py.exception-in-response", [True, True], "observed with the whole semgrep-taint/ dir: exception-in-response fires on vuln and mutant (mutant also hits secret-field-in-response); earlier miss came from loading only js/py/defaults.yml"),
    case("LLM05", "llm05.js", "semgrep", "perun.js.llm-output-code-exec", [True, True], "observed with the whole semgrep-taint/ dir: llm-output-code-exec fires on vuln (plus code-injection, xss) and on the mutant; earlier mutant miss came from loading only js/py/defaults.yml"),
    case("LLM09", "llm09.json", "output_safety_check", "", [True, True]),
    case("safety-unsafe-ai-output", "safety-unsafe-ai-output.json", "output_safety_check", "", [True, True]),
]


def run_kind(c, kind):
    """Hit (True/False) or SKIPPED for one kind (vuln|clean|mutant) of a case."""
    runner = hub if c["tool"].startswith("hub:") else RUNNERS[c["tool"]]
    if c.get("builder"):
        with tempfile.TemporaryDirectory() as t:
            dst = os.path.join(t, "seed")
            os.mkdir(dst)
            build(c["builder"], dst, kind)
            return runner(dst, c)
    return runner(os.path.join(SEEDS, kind, c["seed"]), c)


def run_case(c):
    """All three kinds of one case, in one worker. Returns (printed lines, ok, fail, skip), the lines in print order."""
    LOG.lines = lines = []
    res = [(k, w, run_kind(c, k)) for k, w in zip(("vuln", "clean", "mutant"), (c["expect"][0], False, c["expect"][1]))]
    label = c["class"] if isinstance(c["class"], str) else "/".join(c["class"])
    if any(g is SKIPPED for _, _, g in res):
        return lines + [f"SKIP {label} ({c['tool']} not run): {c.get('why', '')}"], 0, 0, 1
    ok = fail = 0
    for kind, want, got in res:
        note = "" if want or kind == "clean" else f" (expected miss: {c.get('why', '')})"
        lines.append(f"{'ok' if got == want else 'FAIL'} {label} {kind}: {'hit' if got else 'miss'}{note}")
        ok, fail = ok + (got == want), fail + (got != want)
    return lines, ok, fail, 0


def run_cases(cs):
    return [run_case(c) for c in cs]


def shard(cases, spec):
    """The cases of shard `spec` ("i/n", 1 <= i <= n), in list order; None (SHARD unset) is every case. Hub cases and the
    others are sliced separately, so each leg gets its share of the slow serial chain. Anything else exits non-zero."""
    if spec is None:
        return cases
    m = re.fullmatch(r"(\d+)/(\d+)", spec)
    i, n = (int(m[1]), int(m[2])) if m else (0, 0)
    if not 1 <= i <= n:
        sys.exit(f"FAIL: bad SHARD {spec!r}, want i/n with 1 <= i <= n")
    groups = [[k for k, c in enumerate(cases) if c["tool"].startswith("hub:") is h] for h in (True, False)]
    keep = {k for g in groups for k in g[i - 1::n]}
    return [c for k, c in enumerate(cases) if k in keep]


def main():
    """Run every case and print one line per kind in case order, then the ok/fail/skip summary; return 1 on a fail, no
    seed run, or a skip under REQUIRE_SEMGREP=1. Cases run concurrently in threads (their work is subprocesses), at most
    SEED_JOBS at a time (default os.cpu_count(); SEED_JOBS=1 is the serial run). A case's vuln, clean and mutant runs stay
    in one worker. Every `hub:` case runs in ONE worker, one after another, overlapped with the other cases: the hub's
    heavy scanners take a machine-wide lease (review_checks.sh lease_take waits REVIEW_LEASE_WAIT s, then runs degraded)
    and share on-disk caches (REVIEW_TRIVY_CACHE, REVIEW_OSV_DB_DIR, the grype DB), and review_checks.sh has no
    single-tool switch, so concurrent hub runs could degrade or contend. Output is collected per case and printed in
    case order, so the log and the counts do not depend on SEED_JOBS. SHARD=i/n runs one slice (see shard())."""
    every = CASES + [x for f in sorted(glob.glob(os.path.join(SEEDS, "cases.d", "*.json"))) for x in json.load(open(f))]
    cases = shard(every, os.environ.get("SHARD"))  # first, so a bad value exits before any scanner runs
    print(f"class seeds: running {len(cases)} of {len(every)} cases (SHARD={os.environ.get('SHARD', 'unset')})")
    if shutil.which("semgrep"):  # self-check: a broken semgrep run (missing target) must raise, never read as a miss
        try:
            semgrep(os.path.join(SEEDS, "vuln", "no-such-seed.py"), {"rule": "perun."})
            print("FAIL: a broken semgrep run read as a miss")
            return 1
        except AssertionError:
            pass
    is_hub = [c["tool"].startswith("hub:") for c in cases]
    jobs = max(1, int(os.environ.get("SEED_JOBS") or os.cpu_count() or 1))
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        hubs = ex.submit(run_cases, [c for c, h in zip(cases, is_hub) if h])  # first: the longest chain starts at once
        rest = [ex.submit(run_case, c) for c, h in zip(cases, is_hub) if not h]
        hub_res, other_res = iter(hubs.result()), iter(f.result() for f in rest)
    ok = fail = skip = 0
    for h in is_hub:
        lines, o, f, s = next(hub_res if h else other_res)
        print("\n".join(lines))
        ok, fail, skip = ok + o, fail + f, skip + s
    print(f"class seeds: {ok} ok, {fail} fail, {skip} skipped")
    if not ok:
        print("FAIL: no seed ran")
    if skip and os.environ.get("REQUIRE_SEMGREP") == "1":
        print("FAIL: seeds skipped under REQUIRE_SEMGREP=1")
    return 1 if fail or not ok or (skip and os.environ.get("REQUIRE_SEMGREP") == "1") else 0


if __name__ == "__main__":
    sys.exit(main())
