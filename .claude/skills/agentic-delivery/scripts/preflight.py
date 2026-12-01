#!/usr/bin/env python3
"""preflight.py CONFIG.json [--all] [--cache FILE] — run cheap gates first, report every failure together.

WHY: a 20-37 minute commit/push hook cycle failed late on two cheap gates (lint, privacy grep) that take seconds,
costing ~3 wasted cycles. Run this before the hook: all cheap gates run (never stopping at the first failure) and
every failure prints together; expensive gates run only when every cheap gate passed, or always with --all.
CONFIG is JSON, gates in order:
  {"gates": [{"name": "lint", "command": "ruff check .", "cheap": true, "timeout": 60},
             {"name": "tests", "command": "pytest -q", "timeout": 1800}]}
`command` is split with shlex and run WITHOUT a shell (no pipes, globs, `&&`; wrap those in a script file).
Optional top-level `"require_files": [".env.production"]`: each missing path prints `WARN preflight: required file missing` on stderr (warn only, no exit effect).
`cheap` defaults false; `timeout` seconds defaults to 600. Per-gate wall time is merged into --cache (default
.preflight-times.json, keep it gitignored) and the 3 slowest gates of this run print last, to show what to make cheap.
Output, one line per gate: PASS | FAIL (exit N) | TIMEOUT | COULD_NOT_RUN (command not startable) | SKIPPED.
`--check-held BASE` first refuses (exit 1) a HEAD that carries a held PR's work (`held_refusals`), exit 3 when it cannot read the hold state.
Exit: 0 all ran and passed; 1 any FAIL/TIMEOUT; 3 any COULD_NOT_RUN or SKIPPED with no FAIL; 2 bad config.
`--unattended [--repo DIR] [--home DIR]` is the run-start gate for an agent running alone (references/unattended-operating-mode.md): one line per check,
`PASS name` or `FAIL name: <one fix>`, exit 1 on any FAIL, including a check that cannot be evaluated. It reuses sandbox_preflight (sandbox on, ask/deny on
push/merge/release), the destructive_guard.py PreToolUse hook wiring (operating_selfcheck's hook reader), gitleaks for secrets (history, working tree,
staged and untracked files; config and .gitleaksignore pinned as of origin/HEAD, else HEAD, never the working tree; a working-tree .gitleaksignore differing from that ref = FAIL, since gitleaks would honor it; gitleaks missing = FAIL, no fallback),
and `.perun/policy.json` fields `paid_api_calls` (a number), `kill_switch`, `rollback_command`, `credential_scope`. The human gate reads only ~/.claude/settings.json, .claude/settings.json and .claude/settings.local.json (managed/enterprise settings are NOT read), fails on `disableAllHooks: true`, and counts destructive_guard.py only under a PreToolUse matcher that fires on Bash. No CONFIG is read.
After the gates, `clock_lint.py` and `env_lint.py` (`--base origin/main`) run as advisory steps (`WARN clock_lint ...` / `WARN env_lint ...` lines; no exit effect; silently skipped when origin/main or a repo is absent).
A gate that cannot start is never a pass. Timeouts use subprocess timeout only: the direct child is killed, but
grandchildren it spawned are NOT (no process-group kill); keep gate commands single-process or self-limiting.
"""
import argparse, json, os, re, shlex, subprocess, sys, tempfile, time


def _git(*a, inp=None, env=None):
    p = subprocess.run(["git", *a], input=inp, capture_output=True, text=True, env=env)
    return p.returncode, p.stdout


def _patch_ids(range_):
    """Stable patch-ids of the non-merge commits in `range_` (empty on any git failure)."""
    rc, log = _git("log", "-p", "--no-color", "--no-merges", range_)
    return {l.split()[0] for l in _git("patch-id", "--stable", inp=log)[1].splitlines() if l.strip()} if rc == 0 else set()


def held_refusals(base="origin/main", remote="origin"):
    """Refusal lines (#2546), one per open hold-labelled PR whose work HEAD carries; [] when none, with each line naming the held PR and
    the two ways out. The same screen as merge_train.py's `carries`, run before a reviewer approval: HEAD shares a patch-id with the held
    PR's own commits (a merged branch, a merge of an older head and a cherry-pick all match), or the held diff reverse-applies to HEAD's tree
    (squash or amend). The hold list is policy `hold_labels` (default do-not-merge; an unreadable policy raises); the open PRs come from `gh pr list` ($PERUN_GH names
    another gh). The held PR HEAD is itself (same head or branch) is skipped. Side effects: fetches each held head into refs/perun-hold/N.
    Raises RuntimeError when the policy, gh or a fetch fails (fail closed: an unread hold state proves nothing)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import perun_policy
        hold = {h.strip().casefold() for h in perun_policy.load()["hold_labels"]}
    except Exception as e:  # fail closed, as merge_train._held: an unreadable policy must not mean "no hold labels"
        raise RuntimeError(f"policy unreadable ({e})") from e
    p = subprocess.run([os.environ.get("PERUN_GH", "gh"), "pr", "list", "--state", "open", "--limit", "500", "--json",
                        "number,headRefOid,headRefName,labels"], capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f"gh pr list failed: {p.stderr.strip()}")
    me, mine = _git("rev-parse", "HEAD")[1].strip(), _git("rev-parse", "--abbrev-ref", "HEAD")[1].strip()
    ids, out = _patch_ids(f"{base}..HEAD"), []
    for pr in json.loads(p.stdout or "[]"):
        n = pr["number"]
        if not hold & {str(l.get("name", "")).strip().casefold() for l in pr.get("labels") or []} or pr["headRefOid"] == me or pr["headRefName"] == mine:
            continue
        ref = f"refs/perun-hold/{n:d}"
        if _git("fetch", "--quiet", "--no-tags", remote, f"+refs/pull/{n:d}/head:{ref}")[0]:
            raise RuntimeError(f"cannot fetch held PR #{n}")
        how = "a cherry-pick of" if ids & _patch_ids(f"{base}..{ref}") else ""
        if not how:
            patch = _git("diff", "--no-renames", "--binary", f"{base}...{ref}")[1]
            with tempfile.TemporaryDirectory() as d:
                env = {**os.environ, "GIT_INDEX_FILE": os.path.join(d, "index")}
                if patch and _git("read-tree", "HEAD", env=env)[0] == 0 and _git("apply", "--cached", "--check", "-R", inp=patch, env=env)[0] == 0:
                    how = "a copy of"
        if how:
            out.append(f"REFUSED held-carry: carries {how} held PR #{n}; ways out: land #{n} first once its hold lifts, "
                       f"or rebuild this branch from {base} without its commits")
    return out


def run_gate(g):
    """(status, seconds, detail) for one gate."""
    t = time.monotonic()
    try:
        p = subprocess.run(shlex.split(g["command"]), capture_output=True, text=True, timeout=g.get("timeout", 600))
    except subprocess.TimeoutExpired:
        return "TIMEOUT", time.monotonic() - t, f"over {g.get('timeout', 600)}s"
    except (OSError, ValueError, IndexError) as e:  # missing binary, not executable, bad quoting, empty command
        return "COULD_NOT_RUN", time.monotonic() - t, str(e)
    out = (p.stdout + p.stderr).strip().splitlines()
    return ("PASS" if p.returncode == 0 else "FAIL"), time.monotonic() - t, \
        "" if p.returncode == 0 else f"exit {p.returncode}: " + " | ".join(out[-3:])


def preflight(gates, run_all=False):
    """Return [(name, status, seconds, detail)] in config order."""
    res, cheap_ok = [], True
    for cheap in (True, False):
        for g in gates:
            if bool(g.get("cheap")) != cheap:
                continue
            if not cheap and not cheap_ok and not run_all:
                res.append((g["name"], "SKIPPED", 0.0, "cheap gate(s) failed"))
            else:
                s, sec, d = run_gate(g)
                res.append((g["name"], s, sec, d))
                cheap_ok = cheap_ok and (s == "PASS" or not cheap)
    return res


def _gitleaks(repo, td, ref):
    """Run the pinned gitleaks scans; return (hits, error): hits = [(RuleID, where, File, line)], error = "scan: reason" or "". Never reads Secret or Match."""
    import shutil
    g = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True)
    wt = os.path.join(repo, ".gitleaksignore")  # gitleaks loads <source>/.gitleaksignore in addition to -i
    if os.path.lexists(wt):
        r = subprocess.run(["git", "-C", repo, "show", f"{ref}:.gitleaksignore"], capture_output=True)
        if os.path.islink(wt) or not os.path.isfile(wt) or r.returncode or open(wt, "rb").read() != r.stdout:
            return [], f"working-tree .gitleaksignore differs from {ref}; gitleaks would honor it"
    def pin(name, text):
        f = os.path.join(td, name)
        shown = g("show", f"{ref}:.{name}")
        open(f, "w").write(shown.stdout if shown.returncode == 0 else "")
        if name == "gitleaks.toml":
            c = os.path.join(td, "cfg.toml")  # same pattern as review_checks.sh: extend the ref's config, else the defaults
            open(c, "w").write(f'[extend]\npath = "{f}"\n' if shown.returncode == 0 else "[extend]\nuseDefault = true\n")
            return c
        return f
    cfg, ign = pin("gitleaks.toml", ""), pin("gitleaksignore", "")
    env = {k: v for k, v in os.environ.items() if k not in ("GITLEAKS_CONFIG", "GITLEAKS_CONFIG_TOML")}
    new = os.path.join(td, "untracked")
    os.mkdir(new)
    n = 0
    for rel in g("ls-files", "-z", "-o", "--exclude-standard").stdout.split("\0"):
        src = os.path.join(repo, rel)
        if rel and os.path.isfile(src) and not os.path.islink(src):
            os.makedirs(os.path.dirname(os.path.join(new, rel)), exist_ok=True)
            shutil.copy2(src, os.path.join(new, rel))
            n += 1
    scans = [("history", ["git", "--log-opts=--all", repo]), ("worktree", ["git", "--pre-commit", repo]),
             ("staged", ["git", "--pre-commit", "--staged", repo])] + ([("untracked", ["dir", "."])] if n else [])
    hits = []
    for name, cmd in scans:
        rep = os.path.join(td, name + ".json")
        c = [shutil.which("gitleaks"), cmd[0], "-c", cfg, "-i", ign, "--ignore-gitleaks-allow", "--redact", "--no-banner", "--exit-code", "0",
             "-f", "json", "-r", rep, *cmd[1:]]
        try:
            p = subprocess.run(c, capture_output=True, text=True, env=env, timeout=300, cwd=new if name == "untracked" else None)  # relative File paths
            rows = json.load(open(rep))
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            return hits, f"{name}: {type(e).__name__}"
        if p.returncode or not isinstance(rows, list):
            return hits, f"{name}: " + (f"exit {p.returncode}" if p.returncode else "report is not a list")
        hits += [(r.get("RuleID"), (r.get("Commit") or "worktree")[:12], r.get("File"), r.get("StartLine")) for r in rows if isinstance(r, dict)]
    return hits, ""


def unattended(repo=".", home=None):
    """Run-start checks for an unattended run: [(name, fix, note)] with fix "" = PASS. A check that raises is a FAIL ("cannot evaluate"), never a pass.
    Side effects: reads files, runs git and gitleaks read-only, writes temp files only."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import operating_selfcheck, perun_policy, sandbox_preflight as sp
    import shutil
    from pathlib import Path
    repo = os.path.abspath(repo)
    note = {}
    try:
        pol = perun_policy.load(Path(repo, ".perun", "policy.json"))
    except ValueError as e:
        pol = e
    def policy(ok, fix):
        if isinstance(pol, Exception):
            raise ValueError(f"policy unreadable: {pol}")
        return "" if ok(pol) else fix
    def sandbox():
        eff = sp._effective(Path(repo), Path(home) if home else Path.home())
        return "" if eff["enabled"] and eff["retry"] is False else "set sandbox.enabled true and sandbox.allowUnsandboxedCommands false in .claude/settings.json"
    def secrets():
        if not shutil.which("gitleaks"):
            return "not checked: gitleaks missing (install: brew install gitleaks)"
        ref = "origin/HEAD" if subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q", "origin/HEAD"], capture_output=True).returncode == 0 else "HEAD"
        note["secrets"] = f"config pinned to {ref}"
        with tempfile.TemporaryDirectory() as td:
            hits, err = _gitleaks(repo, td, ref)
        if err:
            return f"cannot evaluate ({err})"
        if not hits:
            return ""
        r, w, f, l = hits[0]
        return (f"{r} {w}:{f}:{l}" + (f" (+{len(hits) - 1} more)" if len(hits) > 1 else "")
                + ": rotate it if real; a test fixture is cleared only by a fingerprint in .gitleaksignore or a path rule in .gitleaks.toml merged to " + ref)
    def human():
        gates = ("git push *", "gh pr merge *", "gh release create *")
        home_p = Path(home) if home else Path.home()
        eff = sp._effective(Path(repo), home_p)
        miss = [x for x in gates if not sp._covers(eff["ask"] + eff["deny"], x)]
        if miss:
            return "add to permissions.ask: " + ", ".join(f"Bash({x})" for x in miss)
        wired = False
        for s in (home_p / ".claude/settings.json", Path(repo, ".claude/settings.json"), Path(repo, ".claude/settings.local.json")):
            try:
                cfg = json.loads(s.read_text())
                hooks = cfg.get("hooks", {})
            except (OSError, ValueError, AttributeError):
                continue
            if cfg.get("disableAllHooks") is True:
                return f"remove disableAllHooks from {s}: it switches off destructive_guard.py"
            for m in (hooks.get("PreToolUse") or []):
                try:
                    fires = m.get("matcher", "") in ("", "*") or re.fullmatch(m["matcher"], "Bash")
                except (AttributeError, TypeError, re.error):
                    continue
                wired = wired or (fires and any("destructive_guard.py" in c for c in operating_selfcheck._flatten_commands([m])))
        if wired:
            return ""
        return "register destructive_guard.py under hooks.PreToolUse with a matcher that fires on Bash (see templates/operating-layer.settings.json)"
    checks = [("sandbox", sandbox), ("secrets", secrets),
              ("credentials", lambda: policy(lambda p: p["credential_scope"], 'set "credential_scope" (none, read-only or project) in .perun/policy.json')),
              ("spend-cap", lambda: policy(lambda p: isinstance(p["paid_api_calls"], (int, float)), 'set "paid_api_calls" to a number in .perun/policy.json')),
              ("kill-switch", lambda: policy(lambda p: p["kill_switch"].strip(), 'set "kill_switch" (a stop-file path) in .perun/policy.json')),
              ("rollback", lambda: policy(lambda p: p["rollback_command"].strip(), 'set "rollback_command" in .perun/policy.json')),
              ("human-gate", human)]
    out = []
    for name, fn in checks:
        try:
            out.append((name, fn(), note.get(name, "")))
        except Exception as e:  # noqa: BLE001  fail closed: an unevaluable check is a FAIL
            out.append((name, f"cannot evaluate: {e}", note.get(name, "")))
    return out


def selftest():
    py = lambda c, **k: {"name": c[:6], "command": f"{shlex.quote(sys.executable)} -c {shlex.quote(c)}", **k}
    gates = [py("import sys;sys.exit(1)", cheap=True), py("pass", cheap=True), {"name": "nope", "command": "/no/such/bin x", "cheap": True},
             py("import time;time.sleep(5)", cheap=True, timeout=0.3), py("pass")]
    r = preflight(gates)
    assert [x[1] for x in r] == ["FAIL", "PASS", "COULD_NOT_RUN", "TIMEOUT", "SKIPPED"], r  # all cheap ran; expensive skipped
    assert preflight(gates, run_all=True)[-1][1] == "PASS"
    assert preflight([{"name": "e", "command": ""}])[0][1] == "COULD_NOT_RUN"
    with tempfile.TemporaryDirectory() as t:
        cfg, cache = os.path.join(t, "c.json"), os.path.join(t, "times.json")
        json.dump({"gates": [py("pass", cheap=True)]}, open(cfg, "w"))
        me = [sys.executable, os.path.abspath(__file__), cfg, "--cache", cache]
        o = subprocess.run(me, capture_output=True, text=True)
        assert o.returncode == 0 and "PASS" in o.stdout and "slowest" in o.stdout, o
        assert "pass" in json.load(open(cache)), "wall time cached"
        json.dump({"gates": [py("import sys;sys.exit(2)", cheap=True), py("pass")]}, open(cfg, "w"))
        assert subprocess.run(me, capture_output=True).returncode == 1
        json.dump({"gates": [{"name": "x", "command": "/no/such/bin"}]}, open(cfg, "w"))
        assert subprocess.run(me, capture_output=True).returncode == 3
        open(cfg, "w").write("{")
        assert subprocess.run(me, capture_output=True).returncode == 2
        for bad in ({"timeout": "5"}, {"timeout": 0}, {"timeout": True}, {"cheap": "yes"}):
            json.dump({"gates": [py("pass", **bad)]}, open(cfg, "w"))
            assert subprocess.run(me, capture_output=True).returncode == 2, bad
        json.dump({"gates": [py("pass", cheap=True)]}, open(cfg, "w"))
        for junk in ("[1, 2]", "\xff not json"):  # non-object / unreadable cache is ignored, not a traceback
            open(cache, "w", errors="surrogateescape").write(junk)
            o = subprocess.run(me, capture_output=True, text=True)
            assert o.returncode == 0 and "Traceback" not in o.stderr, o
            assert isinstance(json.load(open(cache)), dict)
        o = subprocess.run(me[:-1] + [os.path.join(t, "no", "dir", "c.json")], capture_output=True, text=True)
        assert o.returncode == 0 and "WARN" in o.stderr and "Traceback" not in o.stderr, o
    print("selftest ok")


def clock_advisory(base="origin/main", tool="clock_lint.py"):
    """Advisory lines from clock_lint.py (real-clock reads, date-literal time bombs; or env_lint.py via `tool`) on files changed vs `base`.
    [] (silently) when not in a repo, `base` is missing, or clock_lint cannot start/finishes late; never raises."""
    try:
        if subprocess.run(["git", "rev-parse", "--verify", "-q", base], capture_output=True).returncode:
            return []
        p = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), tool),
                            "--base", base, "--deadline", "5"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [l for l in p.stdout.splitlines() if l and not l.startswith("COULD_NOT_CHECK")]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("config", nargs="?")
    ap.add_argument("--all", action="store_true", help="run expensive gates even if a cheap gate failed")
    ap.add_argument("--cache", default=".preflight-times.json")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check-held", metavar="BASE", help="first refuse (exit 1) when HEAD carries the work of an open hold-labelled PR; "
                    "BASE is the ref it branched from (origin/main); with no CONFIG, only this check runs")
    ap.add_argument("--unattended", action="store_true", help="run-start gate for an unattended run (see the module doc)")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--home")
    a = ap.parse_args(argv)
    if a.unattended:
        res = unattended(a.repo, a.home)
        for n, fix, nt in res:
            print((f"FAIL {n}: {fix}" if fix else f"PASS {n}") + (f" ({nt})" if nt else ""))
        return 1 if any(r[1] for r in res) else 0
    if a.selftest:
        return selftest() or 0
    if a.check_held:
        try:
            refused = held_refusals(a.check_held)
        except (OSError, ValueError, KeyError, RuntimeError) as e:
            print(f"preflight: hold check could not run: {e}", file=sys.stderr)
            return 3
        print("\n".join(refused))
        if refused or not a.config:
            return 1 if refused else 0
    try:
        cfg = json.load(open(a.config))
        gates = cfg["gates"]
        need = cfg.get("require_files", [])
        assert isinstance(need, list) and all(isinstance(x, str) for x in need), "require_files must be a list of paths"
        assert gates and all(g["name"] and g["command"] for g in gates), "empty name/command"
        for g in gates:
            t = g.get("timeout", 600)
            assert isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0, "timeout must be a positive number"
            assert isinstance(g.get("cheap", False), bool), "cheap must be true or false"
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as e:
        print(f"preflight: bad config: {e!r}", file=sys.stderr)
        return 2
    for f in need:  # never removes or copies anything: a missing env template the build needs is named, not silently absent
        if not os.path.exists(f):
            print(f"WARN preflight: required file missing: {f} (env templates such as .env.production must survive gate prep)", file=sys.stderr)
    res = preflight(gates, a.all)
    for n, s, sec, d in res:
        print(f"{s} {n} ({sec:.1f}s){': ' + d if d else ''}")
    try:
        times = json.load(open(a.cache))
        times = times if isinstance(times, dict) else {}
    except (OSError, ValueError):
        times = {}
    times.update({n: round(sec, 2) for n, s, sec, _ in res if s != "SKIPPED"})
    try:
        tmp = f"{a.cache}.{os.getpid()}.tmp"
        with open(tmp, "w") as fh:
            json.dump(times, fh, indent=1)
        os.replace(tmp, a.cache)
    except (OSError, TypeError, ValueError) as e:
        print(f"WARN: preflight cache not written: {e}", file=sys.stderr)
    sys.stdout.flush()
    for tool in ("clock_lint", "env_lint"):
        for line in clock_advisory(tool=tool + ".py"):
            print(f"WARN {tool} {line}")
    top = sorted((r for r in res if r[1] != "SKIPPED"), key=lambda r: -r[2])[:3]
    print("slowest: " + ", ".join(f"{n} {sec:.1f}s" for n, _, sec, _ in top))
    st = {s for _, s, _, _ in res}
    return 1 if st & {"FAIL", "TIMEOUT"} else 3 if st & {"COULD_NOT_RUN", "SKIPPED"} else 0


if __name__ == "__main__":
    sys.exit(main())
