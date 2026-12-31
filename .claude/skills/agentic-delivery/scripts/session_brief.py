#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=surface at most 3 lines of fleet hygiene at session start, review=2027-01-30
"""session_brief.py — SessionStart hook: at most 3 lines of fleet hygiene, report-only.

WHY: fleets ran stale Perun versions, piled up 130+ finished worktrees and leftover dev servers,
and left ranked P0s unpulled, because the checks existed but nothing surfaced them at start.

Lines (each skipped when its input is missing; nothing is fetched from the network):
  1. `perun <installed> < <origin/main>`: the installed .claude/skills/deep-code-review/VERSION vs
     the Perun checkout's local origin/main ref, plus the update command. The checkout path comes
     from $PERUN_SOURCE, else `<cache>/perun/source` (written by install.sh). Silent when current; a failed read prints NOT CHECKED, never silence or 0.
  2. `N process(es) without a parent ...`: own processes orphaned for an hour or more that kept a core busy, with a cwd
     in this repo's worktrees or a temp folder (ps, then lsof only for candidates). Report only; never prints a command line.
  3. worktrees whose branch is merged into origin/main (`git branch --merged`; a squash-merged
     branch is not seen as merged) and dev servers listening with a cwd inside this repo's
     worktrees (lsof, skipped when missing or denied), each with a copy-paste report/cleanup
     command that points at clean_finished.sh / reap_own.sh. This hook removes and stops nothing.
  4. `Perun copies differ: ...`: the SKILL.md `version:` of each Perun skill in ~/.claude/skills and the
     git root's .claude/.cursor/.agents skills dirs disagree (a stale project copy shadows a newer global one).
     One line total, silent when consistent or unparsable; reads only those files.
  5. the top-ranked item in PRIORITIES.md (queue_guard.ranked_ids; claim status not checked
     offline).
  6. `spend: ...` (after the priority line, so it is the first line cut when the cap bites): the top token_report.py --advise lever
     (at-stake USD, exact command) and, after an --apply, the did-it-work receipt, from the newest prior transcript. Read from a
     cache keyed by transcript, settings and date; a miss starts one detached token_report.py --nudge refresh per 90 s (a lock file; the
     child stops after 60 s and caches "" on failure), so this hook never parses a transcript. A cached line older than 14 days is
     dropped. Policy `spend_nudge=off` mutes it.
Time: all subprocess calls share a 5s budget (BUDGET; env PERUN_BRIEF_BUDGET=<seconds> scales it and each per-call cap, default unchanged); once spent, the rest are skipped.
Output: one JSON object with `additionalContext` (report lines plus the fixed HOST_RULES from subagent_start_inject.py, always) and, when there are report lines, `systemMessage` (shown to the user).
Any error ends the hook silently with exit 0.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


BUDGET = float(os.environ.get("PERUN_BRIEF_BUDGET") or 5.0)  # seconds, shared by every subprocess call in one brief; the env knob (tests on loaded runners) scales it and every per-call cap with it
SCALE = BUDGET / 5.0
_deadline = [float("inf")]


def _run(cmd, timeout):
    """subprocess.run capped by the remaining shared budget; TimeoutExpired once it is spent."""
    left = _deadline[0] - time.monotonic()
    if left <= 0:
        raise subprocess.TimeoutExpired(cmd, 0)
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=min(timeout * SCALE, left))


def _git(repo, *args, timeout=3):
    try:
        r = _run(["git", "-C", str(repo), *args], timeout)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _vtuple(v):
    """Numeric core of a version, padded to 3 parts ("1.2" == "1.2.0"); a prerelease/build suffix is dropped; () if none."""
    t = tuple(int(x) for x in re.split(r"[-+]", v.strip(), maxsplit=1)[0].split(".") if x.isdigit())
    return t + (0,) * (3 - len(t)) if t else ()


def version_line(repo: Path):
    installed = repo / ".claude/skills/deep-code-review/VERSION"
    src = os.environ.get("PERUN_SOURCE")
    if not src:
        f = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "perun" / "source"
        src = f.read_text().strip() if f.is_file() else ""
    if not (src and installed.is_file()):
        return None
    latest = _git(src, "show", "origin/main:.claude/skills/deep-code-review/VERSION")
    have = installed.read_text().strip()
    if not latest:
        return f"perun version NOT CHECKED (could not read origin/main of {src}); installed {have}"
    if _vtuple(latest) <= _vtuple(have):
        return None
    return f"perun {have} < {latest.strip()} on origin/main; update: bash {src}/scripts/update-installed.sh {repo}"


def committed_line(repo: Path):
    """WARN when the Perun copy committed on the default branch is older than the working tree's (local refs only)."""
    import perun_auto_update
    return perun_auto_update.behind_warn(repo)


def worktrees(repo: Path):
    """`[(path, branch)]` from `git worktree list --porcelain` (detached worktrees have branch None)."""
    out, cur = [], None
    for line in (_git(repo, "worktree", "list", "--porcelain") or "").splitlines():
        if line.startswith("worktree "):
            cur = [line[9:], None]
            out.append(cur)
        elif line.startswith("branch refs/heads/") and cur:
            cur[1] = line[18:]
    return [tuple(w) for w in out]


def dev_servers(paths):
    """Pids listening on TCP whose cwd is inside one of `paths`; None when lsof is unusable."""
    try:
        r = _run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fp"], 2)
        pids = sorted({l[1:] for l in r.stdout.splitlines() if l.startswith("p")})
        if not pids:
            return [] if r.returncode in (0, 1) else None
        r = _run(["lsof", "-a", "-d", "cwd", "-p", ",".join(pids), "-Fpn"], 2)
    except (OSError, subprocess.SubprocessError):
        return None
    hits, pid = [], None
    for l in r.stdout.splitlines():
        if l.startswith("p"):
            pid = l[1:]
        elif l.startswith("n") and pid and any(l[1:] == p or l[1:].startswith(p.rstrip("/") + "/") for p in paths):
            hits.append(pid)
    return hits


def _secs(t):
    """Seconds in a ps `time`/`etime` value, `[[dd-]hh:]mm:ss[.ss]` (macOS prints minutes above 59 in `time`)."""
    days, _, clock = t.rpartition("-")
    s = 0.0
    for part in clock.split(":"):
        s = s * 60 + float(part)
    return s + int(days or 0) * 86400


def lost_line(repo: Path):
    """Own processes with parent 1, at least an hour old, on a CPU half of that time or more, whose cwd is in this
    repo's worktrees or a temp folder. Report only: stops nothing and never prints a command line (it can hold secrets).
    """
    # ponytail: parent 1 only; a Linux subreaper (systemd --user) adopting the orphan hides it
    bad = "NOT CHECKED ({}): processes without a parent; this is not zero"
    try:
        r = _run(["ps", "-axo", "pid=,ppid=,uid=,time=,etime="], 2)  # no command lines: they can hold secrets
    except (FileNotFoundError, PermissionError):  # no ps, or a sandbox refuses it: would repeat at every start
        return None
    except (OSError, subprocess.SubprocessError):
        return bad.format("ps failed or timed out")
    if r.returncode != 0:
        # refused, or a small ps without these options (BusyBox): would repeat at every start
        silent = re.search("(?i)not permitted|permission denied|(unrecognized|illegal|invalid) option|-o argument", r.stderr)
        return None if silent else bad.format("ps failed or timed out")
    found = {}
    for row in r.stdout.split("\n"):
        f = row.split(None, 5)
        try:
            if int(f[1]) != 1 or int(f[2]) != os.getuid():
                continue
            cpu, age = _secs(f[3]), _secs(f[4])
            if age >= 3600 and cpu >= age / 2:
                found[str(int(f[0]))] = age
        except (IndexError, ValueError):
            continue
    if not found:
        return None
    try:
        r = _run(["lsof", "-a", "-d", "cwd", "-p", ",".join(found), "-Fpn"], 2)
    except (OSError, subprocess.SubprocessError):
        r = None
    if r is None or (r.returncode != 0 and not r.stdout):
        return bad.format("lsof unavailable or timed out")
    uid_dir = f"claude-{os.getuid()}"
    roots = [p for p, _ in worktrees(repo)] + [f"/tmp/{uid_dir}", f"/private/tmp/{uid_dir}",
                                              os.environ.get("CLAUDE_CODE_TMPDIR"), tempfile.gettempdir()]
    roots = [os.path.realpath(p).rstrip("/") for p in roots if p]
    hits, pid = [], None
    for l in r.stdout.split("\n"):  # not splitlines(): a control character stays inside its folder name
        if l.startswith("p"):
            pid = l[1:]
        elif l.startswith("n") and pid in found:
            cwd = os.path.realpath(l[1:])
            if any(cwd == p or cwd.startswith(p + "/") for p in roots):
                folder = "".join(c for c in cwd if c.isprintable())  # goes into the model's context: short, and the end tells which lane
                folder = folder if len(folder) <= 120 else "..." + folder[-117:]
                hits.append((found[pid], pid, folder))
    if not hits:
        return None
    hits.sort(reverse=True)
    if len(hits) == 1:
        age, pid, folder = hits[0]
        head, one = f"1 process without a parent has kept a core busy for {int(age // 3600)} h: pid {pid} in {folder}", "it"
    else:
        named = ", ".join(f"pid {p} in {d} for {int(a // 3600)} h" for a, p, d in hits[:3])
        head, one = f"{len(hits)} processes without a parent have kept a core busy: {named}", "one"
    return (f"{head}; if a lane of yours left {one} behind, check with `ps -o etime=,comm= -p <pid>` that the pid is still that "
            "process, then stop it and look at the size of that folder; "
            "started on purpose or not yours: leave it.")


def _ledger_count():
    """Leftover count from run_ledger.sh --count (finished = clean_finished.sh checks, so it may call gh); 0 when no ledger, None when the check failed."""
    try:
        r = _run(["bash", str(HERE / "run_ledger.sh"), "--count"], 3)
        return int(r.stdout.strip()) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def hygiene_line(repo: Path):
    wts = worktrees(repo)
    if not wts:
        if not (repo / ".git").exists():
            return None  # not a git repo: nothing to check
        return "NOT CHECKED (git worktree list failed or timed out): merged worktrees, dev servers; this is not zero"
    main_wt = wts[0][0]
    merged, unchecked = set(), []
    out = None
    if _git(repo, "rev-parse", "-q", "--verify", "origin/main"):
        out = _git(repo, "branch", "--merged", "origin/main", "--format=%(refname:short)")
    if out is None:  # no origin/main ref, or git failed/timed out: the merged list is unknown, not empty
        unchecked.append("merged worktrees")
    merged = {b.strip() for b in (out or "").splitlines()}
    done = [p for p, b in wts[1:] if b and b in merged]
    servers = dev_servers([p for p, _ in wts])
    if servers is None:
        unchecked.append("dev servers")
    parts, sc = [], ".claude/skills/agentic-delivery/scripts"
    parent = os.path.commonpath([os.path.dirname(p) for p in done]) if done else ""
    if done:
        parts.append(f"{len(done)} worktree(s) merged into origin/main; review+clean: cd {main_wt} && ROOT={parent} bash {sc}/clean_finished.sh")
    if servers:
        parts.append(f"{len(servers)} dev server(s) listening from this repo's worktrees (pids {' '.join(servers[:5])}); "
                     f"list: bash {main_wt}/{sc}/reap_own.sh --report")
    led = _ledger_count()
    if led:
        parts.append(f"{led} leftover(s) this machine's runs recorded creating (finished worktrees, dev servers); report only: bash {main_wt}/{sc}/run_ledger.sh")
    elif led is None:
        unchecked.append("run ledger")
    if unchecked:
        parts.append(f"NOT CHECKED (git/lsof unavailable or timed out): {', '.join(unchecked)}; this is not zero")
    return "; ".join(parts) or None


def priority_line(repo: Path):
    f = repo / "PRIORITIES.md"
    if not f.is_file():
        return None
    import queue_guard
    text = f.read_text()
    items = queue_guard.ranked(text)
    if not items:
        return None
    return f"top ranked in PRIORITIES.md: {items[0][1][:120]} (claim status not checked offline)"


TOKEN_REPORT = HERE.parent.parent / "agentic-ceo/scripts/token_report.py"  # sibling skill; absent -> no spend line
_SESSION = [None]  # this session's id (hook stdin), so its own fresh transcript is never "the prior one"


def _spawn_refresh(cmd):
    """Start token_report.py detached (it can take seconds on a big transcript); the next SessionStart reads what it cached."""
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _claim(lock: Path, ttl: float) -> bool:
    """Write `lock` (this pid and the time) unless one younger than `ttl` seconds exists; True when this call owns it.

    ponytail: check-then-write, so two hooks starting in the same instant may both spawn (the lock bounds a pile-up, it is not a mutex);
    a stale lock is overwritten, never deleted (this hook deletes nothing). The refresh child removes its own lock when done."""
    try:
        if time.time() - lock.stat().st_mtime < ttl:
            return False
    except FileNotFoundError:
        pass
    except OSError:
        return False
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(f"{os.getpid()} {int(time.time())}")
    except OSError:
        return False
    return True


def spend_line(repo: Path):
    """The cached `token_report.py --nudge` line for the newest prior transcript of `repo`; None when muted, absent or nothing fires.

    Never parses a transcript here: a cache hit (same transcript, settings and UTC date) is a stat and a small JSON read. A miss
    starts a detached refresh (transcripts over NUDGE_MAX_BYTES are skipped; one refresh per NUDGE_LOCK_TTL_S, guarded by `<cache>.lock`;
    the child stops after NUDGE_TIMEOUT_S, shorter than the lock, and caches "" for a failure) and shows the cached line only while the settings are unchanged and the
    cache is under NUDGE_RECEIPT_DAYS old, so an applied lever stops being advertised at once. Policy `spend_nudge=off` mutes it. No network."""
    import perun_policy
    if perun_policy.load(perun_policy.find_policy(str(repo))).get("spend_nudge") == "off" or not TOKEN_REPORT.is_file():
        return None
    if str(TOKEN_REPORT.parent) not in sys.path:
        sys.path.append(str(TOKEN_REPORT.parent))
    import token_report as tr
    project = os.path.realpath(repo)
    sess = tr.newest_transcript(project, _SESSION[0])
    if not sess:
        return None
    key = tr.nudge_key(sess, project)
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "perun" / f"spend-nudge-{hashlib.sha1(project.encode()).hexdigest()[:16]}.json"
    try:
        c, age = json.loads(cache.read_text()), time.time() - cache.stat().st_mtime
    except (OSError, ValueError):
        c, age = None, 0
    if not (isinstance(c, dict) and c.get("key") == key) and os.path.getsize(sess) <= tr.NUDGE_MAX_BYTES \
            and _claim(cache.with_name(cache.name + ".lock"), tr.NUDGE_LOCK_TTL_S):
        _spawn_refresh([sys.executable, str(TOKEN_REPORT), "--nudge", "--session", sess, "--project", project, "--nudge-cache", str(cache)])
    live = isinstance(c, dict) and (c.get("key") or {}).get("c") == key["c"] and age < tr.NUDGE_RECEIPT_DAYS * 86400
    return (c.get("line") or None) if live else None


def merge_line(repo: Path):
    """One resume line when `merge_checkpoint.sh save` left .git/perun-merge-state (a stalled merge)."""
    gd = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=repo, capture_output=True, text=True, timeout=3)
    if gd.returncode or not (Path(gd.stdout.strip()) / "perun-merge-state").is_file():
        return None
    r = subprocess.run(["bash", str(HERE / "merge_checkpoint.sh"), "status"], cwd=repo,
                       capture_output=True, text=True, timeout=3)
    return r.stdout.strip() or None


PERUN_SKILLS = ("agentic-ceo", "agentic-delivery", "business-ops", "communication-structure", "contribution",
                "deep-code-review", "growth-analytics", "idea-critic", "positioning", "product-discovery",
                "product-output-safety")
_VER = re.compile(r"^\s*version:\s*[\"']?(\d[^\"'\s]*)", re.M)


def _skill_version(skill_md: Path):
    """`(tuple, text)` of the frontmatter `version:` in a SKILL.md; None when missing or unparsable."""
    try:
        parts = skill_md.read_text().split("---", 2)
    except (OSError, ValueError):
        return None
    m = _VER.search(parts[1]) if len(parts) == 3 else None
    return (_vtuple(m.group(1)), m.group(1)) if m and _vtuple(m.group(1)) else None


def copy_drift_line(home: Path, root: Path):
    """One line naming the first Perun skill whose copies (global vs project dirs) differ in version.

    Missing locations and unparsable versions are skipped; two locations resolving to one dir
    (cwd is home) count once. None when every copy found agrees."""
    where = [("global", home / ".claude/skills")]
    where += [(f"project {d.split('/')[0]}", root / d / "skills") for d in (".claude", ".cursor", ".agents")]
    drift = []
    for name in PERUN_SKILLS:
        found, seen = [], set()
        for label, d in where:
            key = (d / name).resolve()
            v = None if key in seen else _skill_version(d / name / "SKILL.md")
            seen.add(key)
            if v:
                found.append((v[0], v[1], label))
        if len({f[0] for f in found}) > 1:
            found.sort(key=lambda f: (f[0], f[2] == "global"))  # newest last; global wins ties
            drift.append(f"{name} {found[0][2]} {found[0][1]} < {found[-1][2]} {found[-1][1]}")
    if not drift:
        return None
    more = f" (+{len(drift) - 1} more skills)" if len(drift) > 1 else ""
    return f"Perun copies differ: {drift[0]}{more} — run the updater or update-installed.sh"


def drift_line(repo: Path):
    top = _git(repo, "rev-parse", "--show-toplevel")
    return copy_drift_line(Path.home(), Path(top.strip()) if top else repo)


def brief(repo: Path) -> list:
    """The ≤3 report lines for `repo`; each section is independent and fails silent."""
    lines = []
    _deadline[0] = time.monotonic() + BUDGET
    for fn in (merge_line, version_line, committed_line, lost_line, hygiene_line, priority_line, spend_line, drift_line):
        if time.monotonic() >= _deadline[0]:
            break  # budget spent: skip the remaining sections
        try:
            l = fn(repo)
        except Exception:
            l = None
        if l:
            lines.append(l)
    return _cap(lines)


def _cap(lines):
    """≤3 lines; the drift line and the lost-process line keep reserved slots, so the other lines yield to them."""
    keep = [bool(re.match(r"Perun copies differ|\d+ process(es)? without|NOT CHECKED .*: processes without", l))
            for l in lines]
    room, out = 3 - sum(keep), []
    for l, reserved in zip(lines, keep):
        if reserved or room > 0:
            out.append(l)
            room -= not reserved
    return out


def _selftest() -> int:
    def mk(base, rel, name, ver):
        d = Path(base, rel, name)
        d.mkdir(parents=True)
        d.joinpath("SKILL.md").write_text(f"---\nname: {name}\nmetadata:\n  version: {ver}\n---\nbody\n")

    with tempfile.TemporaryDirectory() as t:
        h, r = Path(t, "home"), Path(t, "repo")
        h.mkdir()
        r.mkdir()
        n = "deep-code-review"
        assert copy_drift_line(h, r) is None  # missing dirs
        mk(h, ".claude/skills", n, '"1.572.0"')
        assert copy_drift_line(h, r) is None  # one location only
        mk(r, ".cursor/skills", n, "1.572.0")
        assert copy_drift_line(h, r) is None  # equal
        mk(r, ".agents/skills", n, "'1.563.0'")
        want = f"Perun copies differ: {n} project .agents 1.563.0 < global 1.572.0 — run the updater or update-installed.sh"
        assert copy_drift_line(h, r) == want, copy_drift_line(h, r)
        mk(r, ".claude/skills", "idea-critic", "1.1.0")
        mk(h, ".claude/skills", "idea-critic", "1.2.0")
        assert copy_drift_line(h, r).endswith("(+1 more skills) — run the updater or update-installed.sh")
        mk(r, ".claude/skills", "positioning", "oops")
        mk(h, ".claude/skills", "positioning", "1.2.0")
        assert "positioning" not in copy_drift_line(h, r)  # unparsable version skipped
        mk(r, ".claude/skills", "not-perun", "1.0.0")
        mk(h, ".claude/skills", "not-perun", "2.0.0")
        assert "not-perun" not in copy_drift_line(h, r)  # foreign skills ignored
        assert copy_drift_line(h, h) is None  # cwd is home: one dir counted once
        h2, r2 = Path(t, "h2"), Path(t, "r2")
        mk(r2, ".claude/skills", "growth-analytics", "1.10.0")
        mk(h2, ".claude/skills", "growth-analytics", "1.9.0")
        assert "global 1.9.0 < project .claude 1.10.0" in copy_drift_line(h2, r2)  # numeric, not string, order
    d = "Perun copies differ: x"
    assert _cap(["a", "b", "c", d]) == ["a", "b", d]  # drift keeps its slot
    assert _cap(["a", "b", "c"]) == ["a", "b", "c"] and _cap([d]) == [d] and _cap([]) == []
    assert _vtuple("1.2") == _vtuple("1.2.0") == (1, 2, 0)
    assert _vtuple("1.2.0-beta") == (1, 2, 0) and _vtuple("1.10.0+b5") > _vtuple("1.9.9")
    assert _vtuple("oops") == () and _vtuple("") == ()
    print("session_brief selftest ok")
    return 0


def main() -> int:
    if "--selftest" in sys.argv[1:]:
        return _selftest()
    try:
        try:
            hook = json.load(sys.stdin)
            cwd, _SESSION[0] = hook.get("cwd"), hook.get("session_id")
        except Exception:
            cwd = None
        repo = Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd())
        try:
            from subagent_start_inject import HOST_RULES  # one source of truth for the always-on host rules
        except Exception:
            HOST_RULES = ""  # never let a bad import drop the report lines
        lines = brief(repo)
        text = "\n".join(lines)
        out = {"hookSpecificOutput": {"hookEventName": "SessionStart",
                                      "additionalContext": "\n".join(x for x in (text, HOST_RULES) if x)}}
        if text:
            out["systemMessage"] = text  # report lines only; host rules stay model-side
        if text or HOST_RULES:
            print(json.dumps(out))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
