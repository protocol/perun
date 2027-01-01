#!/usr/bin/env python3
"""perun doctor: report whether an installed Perun actually runs in a repo.

Usage: python3 scripts/perun_doctor.py [REPO] [--fix [--yes]] [--home DIR] [--branches | --branches-warning REMOTE]

Checks, in plain language: installed version vs this checkout (and the global copy, and a Claude Code plugin copy: plugin_copy),
hook entries whose files exist (with the files that a Perun script beside them imports), shipped hook scripts that nothing calls, forked copies
that drifted from the checkout (sha256), janitor/scheduler presence, policy file, a WARN when user.email is not a noreply form
but the default branch's recent commits are (identity_gate.py), and the sandbox probe (git, ssl, network, local bind,
~/.cache write; DCR_NO_PROBE=1 skips it), branches on origin without an open pull request (leftover_branches; a lead,
NOT CHECKED without network or gh; `--branches` prints only that list and nothing is ever deleted), free disk space on the repo's volume (disk_free; INFO under DCR_NO_PROBE=1), and an advisory
"To run autonomously, add:" section from sandbox_preflight.py (read-only advice: the permissions, sandbox excludes and
domains this repo's own flows need; it never changes the exit code).
Exit 0 = the install works (other WARN rows are advice, INFO rows optional add-ons), 1 = broken or out of date: a
FAIL row, or a WARN row that a reinstall repairs (FIXABLE).
`--advice` prints the permissions list for autonomous runs. `--fix` prints a plan (and what default-on would add), needs a typed yes on a TTY or --yes, then
re-runs the recorded install flags via scripts/update-installed.sh (skills are backed up
by install.sh first), and re-checks. Stdlib only; read-only without --fix.
"""
import argparse, hashlib, json, math, os, re, shlex, shutil, subprocess, sys, time
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
SKIP = {".git", "node_modules", ".venv", "__pycache__", "worktrees", "skill-backups"}
SKILL_HOSTS = (".claude", ".cursor", ".agents", ".codex", ".gemini", ".opencode", ".github", ".windsurf", ".hermes", ".kiro", ".cline", ".roo", ".factory", ".qwen", ".grok")  # every root install.sh can write
HOOK_SCRIPTS = ("pipe_mask_guard.py", "bypass_guard.py", "destructive_guard.py", "subagent_start_inject.py", "handback_cap.py", "context_nudge.py", "lane_resume_nudge.py", "lane_cwd_guard.py", "ceo_altitude_guard.py", "comms_guard.py", "outcome_claim_guard.py", "landing_watchdog.py", "stall_guard.py", "reply_cap.py", "decision_gate.py", "repeat_poll_guard.py", "subagent_brief_lint.py", "finding_guard.py", "flow_alarm.py", "freeze_hook.py", "privacy_guard.py", "stamp_guard.py")  # operating-layer template


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def ver(d):
    f = Path(d) / ".claude/skills/deep-code-review/VERSION"
    return f.read_text().strip() if f.is_file() else None


def skill_ver(p):
    """Version string of a SKILL.md from its leading frontmatter `version:` (1-4 dot-separated ints of at most 9 digits); None when
    the path is not a file, the file does not start with `---`, the field is missing or the value is not that shape. Reads only
    the first 8 KB, so a huge or hostile file costs nothing."""
    try:
        if not Path(p).is_file():  # before open(): a FIFO would block
            return None
        with open(p, errors="ignore") as f:
            text = f.read(8192)
        head = text.split("---", 2)[1] if text.startswith("---") else ""
    except (OSError, IndexError):
        return None
    m = re.search(r'(?m)^\s*version:\s*["\']?([^"\'\s]+)["\']?\s*$', head)
    return m.group(1) if m and re.fullmatch(r"\d{1,9}(\.\d{1,9}){0,3}", m.group(1)) else None


def _vkey(v):
    """Comparable key for a skill_ver string: int tuple without trailing zeros, so 1.2 == 1.2.0 and 1.10 > 1.2."""
    t = [int(x) for x in v.split(".")]
    while len(t) > 1 and not t[-1]:
        t.pop()
    return tuple(t)


def update_cmd(target):
    """The one command that takes the newest release into `target` (the README "Update Perun" recipe): fast-forward this checkout,
    then replay the target's recorded install flags. Pure string; run it yourself (with the ! prefix if the agent's sandbox or the
    permission classifier blocks it)."""
    return f"git -C {shlex.quote(str(SRC))} pull --ff-only && DCR_NO_PULL=1 bash {shlex.quote(str(SRC / 'scripts/update-installed.sh'))} {shlex.quote(str(target))}"


def shadowed_skills(repo, home):
    """(status, detail) for the "stale local skills" row. Claude Code resolves a same-named skill personal over project, so the
    global copy (home/.claude/skills/<perun skill>) wins over a repo-local .claude/skills one. WARN when the GLOBAL copy is older
    than the repo-local one (the stale global one runs and hides the newer local copy): names both versions and paths and prints
    the command that updates the home-directory install. INFO when only a repo-local copy is older: unused where a global copy
    exists, but it still runs for teammates and cloud sessions without one. Only .claude/skills is read (other tools' skill
    folders have their own precedence rules). Plugin skills are namespaced (`plugin:skill`), so they are not compared. Equal
    versions give OK; a missing side, an unparsable version, repo == home, or a local file that is the global file (symlink)
    compares nothing (INFO n/a). Read-only."""
    na = ("INFO", "n/a (no repo-local skill with a distinct global copy to compare)")
    if repo.resolve() == home.resolve():
        return na
    old_glob, old_loc, compared = [], [], 0
    for d in sorted((SRC / ".claude/skills").glob("*/SKILL.md")):
        n = d.parent.name
        lp, gp = repo / ".claude/skills" / n / "SKILL.md", home / ".claude/skills" / n / "SKILL.md"
        lv, gv = skill_ver(lp), skill_ver(gp)
        if not (lv and gv) or lp.resolve() == gp.resolve():
            continue
        compared += 1
        if _vkey(gv) < _vkey(lv):
            old_glob.append(f"{n}: global {gv} ({gp}) is older than repo-local {lv} ({lp})")
        elif _vkey(gv) > _vkey(lv):
            old_loc.append(n)
    if old_glob:
        return "WARN", f"{len(old_glob)} global skill(s) hide a newer repo-local copy, so the stale global one runs: " + "; ".join(old_glob[:3]) + (" ..." if len(old_glob) > 3 else "") + ". Update the home-directory install: " + update_cmd(home)
    if old_loc:
        return "INFO", f"{len(old_loc)} repo-local skill(s) older than the global copy: unused here, but still run for teammates and cloud sessions without a global copy ({', '.join(old_loc[:3])}{' ...' if len(old_loc) > 3 else ''})"
    return ("OK", f"{compared} repo-local skill(s) match the global copy") if compared else na


def installed_skills(repo, home):
    """One line naming, per tool folder (SKILL_HOSTS) of the repo and of the home folder (marked `~`), the Perun skills it holds:
    how many, their version and how many are links to that tree's .claude copy. Only names this checkout ships count; a
    skill without a readable SKILL.md (a dangling link, say) does not. Each skill numbers itself, so the version is that of
    deep-code-review (the release); a folder without it lists the versions it has. Folders without Perun skills are left out, and so
    is one that cannot be read (os.path, not Path: before Python 3.14 is_file() raises on such a folder, before 3.13 resolve() on a link loop). Reads only."""
    shipped = [p.parent.name for p in (SRC / ".claude/skills").glob("*/SKILL.md")]
    out = []
    for mark, root in (("", repo), ("~/", home)):
        if mark and home.resolve() == repo.resolve():
            break
        for host in SKILL_HOSTS:
            found = [d for d in (root / host / "skills" / n for n in shipped) if os.path.isfile(d / "SKILL.md")]
            if not found:
                continue
            links = 0 if host == ".claude" else sum(os.path.realpath(d) == os.path.realpath(root / ".claude/skills" / d.name) for d in found)
            text = f"{mark}{host}: {len(found)}" + ("" if out else " skill" if len(found) == 1 else " skills")
            if links == len(found):
                text += ", links to .claude"
            else:
                vers = {skill_ver(d / "SKILL.md") for d in [d for d in found if d.name == "deep-code-review"] or found}
                text += ", " + "/".join(sorted(vers - {None}, key=_vkey) + ["no version"] * (None in vers))
                text += f", {links} of them link to .claude" if links else ""
            out.append(text)
    return "; ".join(out) or "no Perun skill in a tool folder of the repo or of the home folder"


def plugin_copy(home, latest):
    """(status, detail) for the "plugin copy" row, or None: the perun@perun entries of `claude plugin list --json`, in any scope.
    None under DCR_NO_PROBE, without a `claude` program or an entry, or without a config folder, because the program would
    create one. INFO "not read" when the call or its answer fails.
    WARN when an entry is older than `latest`. An enabled plugin beside an own copy in `home` is named (skills listed twice).
    The call runs in `home` with HOME set to it and nonessential traffic off; CLAUDE_CONFIG_DIR is unset when `home` is not the
    real home, or the program would read the real one."""
    exe = shutil.which("claude")
    if os.environ.get("DCR_NO_PROBE") or not exe:
        return None
    env = dict(os.environ, HOME=str(home), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    if home.resolve() != Path.home().resolve():
        env.pop("CLAUDE_CONFIG_DIR", None)
    if not Path(env.get("CLAUDE_CONFIG_DIR") or home / ".claude").is_dir():
        return None
    try:
        r = subprocess.run([exe, "plugin", "list", "--json"], cwd=home, env=env, capture_output=True, text=True, timeout=15, check=True)
        found = [(e["version"], e.get("scope"), e.get("enabled")) for e in json.loads(r.stdout) if e.get("id") == "perun@perun"]
        if not all(re.fullmatch(r"\d{1,9}(\.\d{1,9}){0,3}", v) for v, _, _ in found):
            raise ValueError("odd version")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return "INFO", "not read"
    if not found:
        return None
    old = [f"{v} ({s})" for v, s, _ in found if latest and _vkey(v) < _vkey(latest)]
    status, detail = "OK", "plugin " + ", ".join(f"{v} ({s})" for v, s, _ in found)
    if old:
        status, detail = "WARN", f"plugin {', '.join(old)}, checkout {latest}: run `claude plugin update perun@perun`; auto-update is off until you turn it on"
    if any(on for _, _, on in found) and ver(home):
        status = "INFO" if status == "OK" else status
        detail += "; skills are listed twice (plugin and ~/.claude/skills): keep one, e.g. `claude plugin disable perun@perun` (also turns off the /perun: commands and plugin hooks)"
    return status, detail


def auto_update():
    """perun_auto_update imported from this checkout (tag parsing, canonical remote and the log path live there, not here)."""
    d = str(SRC / ".claude/skills/agentic-delivery/scripts")
    if d not in sys.path:
        sys.path.insert(0, d)
    import perun_auto_update
    return perun_auto_update


def _last_log(target):
    """Last updater log line for `target` (the text after its path), or None. Reads only the log's tail."""
    try:
        with open(auto_update().cache() / "auto-update.log", "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            lines = f.read().decode(errors="replace").splitlines()
    except OSError:
        return None
    keys = {f" {target} ", f" {target.resolve()} "}  # the updater logs the path as given; match it resolved or not
    for ln in reversed(lines):
        for key in keys:
            if key in ln:
                return ln.split(key, 1)[1].strip()
    return None


def newest_release(repo, home):
    """[(status, row name, detail)] comparing each install that has a `.claude/.perun-install.json` marker (repo; home when
    distinct) with the newest `vX.Y.Z` tag, from one `git ls-remote --tags --refs` per distinct remote (no token, GIT_TERMINAL_PROMPT=0, 10 s
    timeout). Each row shows the updater's last log line for that target (its skip reason) and the command that takes the release
    now. Never WARN or FAIL: an unreachable remote or a timeout is INFO "newest release: unknown (offline)"; behind is INFO
    because the cooldown can legitimately hold a fresh tag. No marker = INFO. Side effect: one git subprocess."""
    pa = auto_update()

    def mark(t):  # the marker the updater would use: the real one, else a legacy install's synthetic one
        try:
            return json.loads((t / ".claude/.perun-install.json").read_text())
        except OSError:
            return pa.legacy_marker(t) if not (t / ".claude/.perun-install.json").exists() else None
        except ValueError:
            return None

    targets = [(n, t) for n, t in (("newest release", repo), ("newest release (global)", home)) if (t / ".claude/.perun-install.json").is_file() or pa.legacy_marker(t)]
    if len({t.resolve() for _, t in targets}) < len(targets):
        targets = targets[:1]
    if not targets:
        return [("INFO", "newest release", "n/a (no .claude/.perun-install.json install marker: update by hand, see docs/getting-started.md section 4)")]
    marks = {}
    for n, t in targets:
        m = mark(t)
        try:
            r = m["remote"]
            marks[n] = (m["version"], pa.CANONICAL_REMOTE if isinstance(r, str) and pa.is_canonical(r) else r)
        except (KeyError, TypeError):
            marks[n] = None
    tags = {}  # one ls-remote per distinct remote; each row reads its own marker's remote
    for m in marks.values():
        if m and isinstance(m[1], str) and m[1] and m[1] not in tags:
            tags[m[1]] = []
            try:
                ls = pa.git("ls-remote", "--tags", "--refs", "--", m[1], timeout=10)  # "--": a repo-controlled remote is a repository, never a flag
                if ls.returncode == 0:
                    tags[m[1]] = [v for r in ls.stdout.splitlines() if "\trefs/tags/" in r for v in [pa.version(r.split("refs/tags/", 1)[1])] if v]
            except (OSError, subprocess.TimeoutExpired):
                pass
    rows = []
    for n, t in targets:
        m, last = marks[n], _last_log(t)
        tail = f"; updater log: {last}" if last else "; updater log: no line for this target"
        have = pa.version(m[0]) if m and isinstance(m[0], str) else None
        rt = tags.get(m[1]) if m and isinstance(m[1], str) else None
        if have is None or rt is None:
            rows.append(("INFO", n, "n/a (install marker has no readable version or remote; reinstall once to record them)" + tail))
        elif not rt:
            rows.append(("INFO", n, "newest release: unknown (offline)" + tail))
        elif max(rt) > have:
            rows.append(("INFO", n, f"v{'.'.join(map(str, max(rt)))} is out, installed {m[0]} (a tag younger than the cooldown, policy auto_update_delay_h, may still be waiting){tail}. Take it now: {update_cmd(t)}"))
        else:
            rows.append(("OK", n, f"installed {m[0]} is the newest release{tail}"))
    return rows


def _git_files(root):
    """Tracked + untracked-not-ignored files when root is a git work-tree root, else None."""
    g = ["git", "-C", str(root)]
    r = subprocess.run(g + ["rev-parse", "--show-prefix"], capture_output=True, text=True)
    if r.returncode or r.stdout.strip():
        return None
    out = subprocess.run(g + ["ls-files", "-z", "-co", "--exclude-standard"], capture_output=True, text=True).stdout
    return [f for f in out.split("\0") if f]


def walk(root, depth=6):
    files = _git_files(root)
    if files is not None:  # never descend into nested worktrees or ignored build dirs
        for f in files:
            parts = Path(f).parts
            if len(parts) - 1 <= depth and not SKIP.intersection(parts) and (Path(root) / f).is_file():
                yield Path(root) / f
        return
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP]
        if len(Path(dp).relative_to(root).parts) > depth:
            dn[:] = []
        for f in fn:
            yield Path(dp) / f


def read_settings(f):
    """The settings file `f` as Claude Code settings: a byte order mark is skipped, an empty file is {}. Raises OSError or ValueError."""
    text = f.read_text(encoding="utf-8-sig")
    return json.loads(text) if text.strip() else {}


def hook_commands(repo, names=("settings.json", "settings.local.json")):
    cmds = []
    for n in names:
        f = repo / ".claude" / n
        try:
            hooks = read_settings(f).get("hooks", {})
        except (OSError, ValueError):
            continue
        for entries in hooks.values():
            for e in entries:
                cmds += [h.get("command", "") for h in e.get("hooks", [])]
    return cmds


def home_hooks(repo, home=None):
    """The "home hooks" text when `repo` is the home folder and its settings.local.json holds Perun hook commands (script
    below .claude/skills/) whose script settings.json does not run too, else "". Claude Code reads that local file only for
    sessions started in the home folder. The text also counts the hooks of `install.sh --global-guards`, which run everywhere.
    install.sh prints the same text. Read-only."""
    home = Path(home or Path.home())
    if Path(repo).resolve() != home.resolve():
        return ""
    local, shared = ([m[1] for c in hook_commands(home, (f,)) if (m := re.search(r"\.claude/skills/\S*?([\w-]+\.py)", c))] for f in ("settings.local.json", "settings.json"))
    n = sum(s not in shared for s in local)
    every = sum(c.endswith("# Perun, for every project") for c in hook_commands(home, ("settings.json",)))
    on = f'Guards that run in every project: {every}, the hooks in ~/.claude/settings.json that end with "for every project".' if every else ""
    return (f"{n} Perun hooks run only in sessions started in the home folder. To have them in a project, install Perun there. "
            + (on or "For three guards in every project, run install.sh --global-guards.") +
            " Do not move them to ~/.claude/settings.json by hand: in a project without Perun they block every prompt.") if n else on


def settings_env(repo):
    env = {}
    for n in ("settings.json", "settings.local.json"):
        try:
            env.update(read_settings(repo / ".claude" / n).get("env", {}))
        except (OSError, ValueError, AttributeError):
            pass
    return env


def flag_words(repo):
    """Flags from the tracked record plus the untracked machine-local one."""
    out = []
    for n in (".dcr-install-flags", ".dcr-install-flags.local"):
        f = repo / ".claude" / n
        # update-installed.sh honors these three only from the local file
        out += [w for w in (f.read_text().split() if f.is_file() else [])
                if n.endswith(".local") or w not in ("--apply-operating-layer", "--with-operating-layer", "--no-sandbox")]
    return out


DB_BINS = ("postgres", "postmaster", "mysqld", "mongod", "redis-server")
DB_DIR = re.compile(r"(?:\s-D\s*|--datadir[= ]|--dbpath[= ]|--dir[= ])(/[^\s]+)")


def orphan_dbs(ps_text):
    """[(pid, data_dir)] for dev-DB servers (postgres, mysqld, mongod, redis-server) whose absolute data dir no longer exists on
    disk, e.g. its worktree was removed while the server kept running. `ps_text` is `ps -A -o pid=,command=` output. Read-only:
    nothing is killed or deleted; the caller prints the owner's cleanup command."""
    out = []
    for ln in ps_text.splitlines():
        pid, _, cmd = ln.strip().partition(" ")
        m = DB_DIR.search(" " + cmd)
        if pid.isdigit() and m and os.path.basename(cmd.split()[0]) in DB_BINS:
            rest = (" " + cmd)[m.start(1):]  # the path may hold spaces: gone only if no whitespace-joined prefix exists
            words = rest.split(" ")
            if not any(os.path.exists(" ".join(words[:i])) for i in range(1, len(words) + 1)):
                out.append((int(pid), m.group(1)))
    return out


def review_scanners(repo):
    """(status, detail) for the "review scanners" row, from the record review_checks.sh leaves in <git-common-dir>/review-checks-last.json
    ({"ts", "wired", "not_run", "fixable", "partial"}). WARN when the last run had wired scanners that did not run, or ran without their
    offline cache, and a provision fixes it (names the tools and the one command to run yourself; an osv-scanner fix carries this repo as DIR,
    so the provision re-downloads its ecosystems' DBs). INFO when nothing is recorded or the record is unreadable (never a guess), when the
    tools that did not run have no provisioning fix, and when a scanner ran with a partial scope (trivy secret-only, semgrep with errors:
    "partial", absent in older records). OK when everything wired ran in full. Read-only: runs `git rev-parse` and reads one small file."""
    try:
        g = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        d = json.loads((Path(repo) / g / "review-checks-last.json").read_text())
        wired, bad, fix = (list(map(str, d[k])) for k in ("wired", "not_run", "fixable"))
        part = list(map(str, d.get("partial") or []))
        when = time.strftime("%Y-%m-%d", time.localtime(int(d["ts"])))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, OverflowError):
        return "INFO", "no readable review_checks.sh record in this repo (each run but an `--only` one writes one): not checked"
    seen = f"last review_checks run {when}: ran {len(wired) - len(bad)} / wired {len(wired)}"
    if fix:
        # a bare --print treats any one ecosystem's osv zip as a warm cache and may emit nothing, so an osv fix names this repo as DIR
        cmd = f"bash {shlex.quote(str(SRC / '.claude/skills/deep-code-review/scripts/provision_tools.sh'))} --print" + (f" {shlex.quote(str(repo))}" if "osv-scanner" in fix else "")
        return "WARN", f"{seen}; fixable: {', '.join(fix)}. Run `{cmd}`, paste the one line it prints yourself outside the sandbox (it installs tools and warms offline caches), then re-run review_checks.sh"
    notes = ([f"not run: {', '.join(bad)}"] if bad else []) + ([f"partial scope: {', '.join(part)}"] if part else [])
    return ("INFO", f"{seen}; {'; '.join(notes)} (no provisioning fixes it, see the NOT RUN and partial lines)") if notes else ("OK", seen)


def disk_free(repo):
    """(status, detail) for the "disk free" row: FAIL under PERUN_DISK_FAIL_GB (default 10) GiB free on repo's volume, WARN under
    PERUN_DISK_WARN_GB (default 50), else OK; below the warn line the detail names reclaim_disk.sh. Invalid thresholds (not finite,
    negative, fail above warn) fall back to the defaults with a note. INFO when the volume cannot be read. Read-only, no subprocess."""
    note = ""
    try:
        warn_gb, fail_gb = float(os.environ.get("PERUN_DISK_WARN_GB", 50)), float(os.environ.get("PERUN_DISK_FAIL_GB", 10))
        ok = math.isfinite(warn_gb) and math.isfinite(fail_gb) and 0 <= fail_gb <= warn_gb
    except ValueError:
        ok = False
    if not ok:
        warn_gb, fail_gb, note = 50.0, 10.0, " [ignored invalid PERUN_DISK_WARN_GB/PERUN_DISK_FAIL_GB: need finite 0 <= fail <= warn; defaults used]"
    try:
        free = shutil.disk_usage(repo).free / 2**30
    except OSError:
        return "INFO", "could not read free space: not checked"
    return ("FAIL" if free < fail_gb else "WARN" if free < warn_gb else "OK",
            f"{free:.1f} GiB free on the repo's volume (warn < {warn_gb:g}, fail < {fail_gb:g}; PERUN_DISK_WARN_GB / PERUN_DISK_FAIL_GB)" + note
            + (f". List finished lane worktrees and merged branches: bash '{SRC}/.claude/skills/agentic-delivery/scripts/reclaim_disk.sh' (--apply removes them)" if free < warn_gb else ""))


def check(repo, home):
    rows = []  # (status, check, detail)
    add = lambda s, c, d: rows.append((s, c, d))
    flags = repo / ".claude/.dcr-install-flags"
    flagtxt = flag_words(repo)
    latest, mine = ver(SRC), ver(repo)
    if not mine:
        add("FAIL", "installed version", "deep-code-review not installed in this repo")
    elif latest and mine != latest:
        add("WARN", "installed version", f"repo has {mine}, checkout has {latest}")
    else:
        add("OK", "installed version", f"{mine} (matches checkout)")
    g = ver(home)
    if g and latest and g != latest:
        how = ("auto-updates after the cooldown, only when a session starts in the home folder or in a project with its own install, unless auto_update is off in the project's or ~/.perun/policy.json (default on); if you work only in other projects, update it by hand; to take it now" if (home / ".claude/.perun-install.json").is_file()
               else "stays manual, since ~/.claude has no .perun-install.json; update it")
        add("WARN", "global copy", f"~/.claude has {g}, checkout has {latest} (stale; a global install {how}). Run this yourself (type it with the ! prefix if the permission classifier blocks agents or the agent's sandbox write-protects .claude): {update_cmd(home)}")
    else:
        add("OK", "global copy", g or "none")
    st, detail = shadowed_skills(repo, home)
    add(st, "stale local skills", detail)
    add("INFO", "installed skills", installed_skills(repo, home))
    if row := plugin_copy(home, latest):
        add(row[0], "plugin copy", row[1])
    if os.environ.get("DCR_NO_PROBE"):
        add("INFO", "newest release", "not checked (DCR_NO_PROBE set; it needs the network)")
    else:
        rows += newest_release(repo, home)
    if not flags.is_file():
        add("WARN", "install record", ".claude/.dcr-install-flags missing: --fix cannot replay your flags")
    # hooks reference existing files
    cmds = [re.sub(r'"?\$\{?CLAUDE_PROJECT_DIR\}?/?"?', "", c) for c in hook_commands(repo)]  # project-dir anchored paths resolve against repo
    at = lambda m: home / m.partition("/")[2] if m[:1] == "$" else repo / m  # the hooks for every project name $HOME
    named = {m for c in cmds for m in re.findall(r"(?:\$\{?HOME\}?/)?[\w./-]+\.(?:py|sh)\b", c)}
    ships = {p.name: p.parent for p in (SRC / ".claude/skills").glob("*/scripts/*.py")}
    for d in {os.path.dirname(m) for m in named}:  # with what a Perun script there imports: a guard without that file refuses every command, or checks none
        for p in at(d).glob("*.py"):
            if p.name in ships and p.is_file():
                named |= {os.path.join(d, n + ".py") for n in re.findall(r"^(?:from|import) (\w+)", p.read_text(errors="ignore"), re.M) if (ships[p.name] / (n + ".py")).is_file()}
    missing = sorted(m for m in named if not (at(m).is_file() and os.access(at(m), os.R_OK)))
    for n in ("settings.json", "settings.local.json"):  # hook_commands skips what it cannot read, so say it here
        f = repo / ".claude" / n
        try:
            if f.exists():
                read_settings(f)
        except (OSError, ValueError):
            # the local file is often only permissions and env: the install is broken there only when hooks stand in it
            try:
                hooked = n == "settings.json" or b'"hooks"' in f.read_bytes()
            except OSError:
                hooked = True  # unreadable: cannot tell, so fail
            add("FAIL" if hooked else "WARN", "hook settings", f".claude/{n} cannot be read as JSON" + (", so none of its hooks run" if hooked else ""))
    add("FAIL" if missing else "OK", "hook files exist", ("missing: " + ", ".join(missing)) if missing else f"{len(cmds)} hook command(s) resolve")
    if note := home_hooks(repo, home):
        add("INFO", "home hooks", note)
    lane = repo / ".claude/agents/delivery-lane.md"  # the installer writes it only when absent, so an older one keeps every tool
    if lane.is_file() and not re.search(r"^(?:tools|disallowedTools)\s*:", lane.read_text(encoding="utf-8", errors="replace").partition("\n---")[0], re.M):
        add("INFO", "lane tools", ".claude/agents/delivery-lane.md starts its lanes with every connected (MCP) tool, paid for on each turn. If they need none, add the line `disallowedTools: mcp__*` below `model:` in its head")
    rel = sorted({c for c in hook_commands(repo) if re.search(r"(?:^|[\s=])\.{0,2}/?\.claude/", c)})
    if rel:  # cwd-relative: breaks (silently) when the cwd is not the repo root, e.g. inside a worktree
        add("WARN", "hook paths", f"{len(rel)} hook command(s) use relative .claude/ paths and fail outside the repo root; re-run install.sh --apply-operating-layer (restart sessions after): " + "; ".join(rel[:2]))
    env = settings_env(repo)
    if str(env.get("CLAUDE_CODE_SUBAGENT_MODEL_FORCE")) in ("1", "true") and "haiku" in str(env.get("CLAUDE_CODE_SUBAGENT_MODEL", "")).lower():
        add("WARN", "subagent model", "FORCE=1 pins every subagent to haiku (overrides lane agents; junk commits, lost hand-backs): pin to sonnet or unset FORCE")
    # mechanisms with no caller
    opted_out = "--no-operating-layer" in flagtxt
    sd = repo / ".claude/skills/agentic-delivery/scripts"
    if sd.is_dir():
        unwired = [s for s in HOOK_SCRIPTS if (sd / s).is_file() and not any(s in c for c in cmds)]
        if unwired and opted_out:
            add("OK", "hooks wired", "operating layer opted out (--no-operating-layer)")
        elif unwired:
            add("FAIL", "hooks wired", "installed but never runs: " + ", ".join(unwired) + " (no hook calls them)")
        else:
            add("OK", "hooks wired", "operating-layer hooks all call their scripts")
        callers = "".join(cmds)
        for w in (repo / ".github/workflows").glob("*") if (repo / ".github/workflows").is_dir() else []:
            callers += w.read_text(errors="ignore")
        for f in (repo / ".claude/loops").glob("*") if (repo / ".claude/loops").is_dir() else []:
            callers += f.read_text(errors="ignore")
        scripts = sorted(p for p in (repo / ".claude/skills").glob("*/scripts/*") if p.is_file())
        texts = {p: p.read_text(errors="ignore") for p in scripts}
        idle = [p.name for p in scripts if p.name not in callers and not any(p.name in t for q, t in texts.items() if q != p)]
        if idle:
            add("INFO", "manual-only scripts", f"{len(idle)} script(s) no hook/workflow/loop/script calls: " + ", ".join(idle[:8]) + (" ..." if len(idle) > 8 else ""))
    # drift: skill copies and loose forks vs checkout
    drift = []
    srcfiles = {}
    for p in walk(SRC / ".claude/skills"):
        srcfiles.setdefault(p.name, []).append(sha(p))
    for host in SKILL_HOSTS:
        base = repo / host / "skills"
        for p in walk(base) if base.is_dir() else ():
            rel = p.relative_to(base)
            s = SRC / ".claude/skills" / rel
            if rel.parts[:2] == ("deep-code-review", "references") and (SRC / "docs" / rel.name).is_file():
                s = SRC / "docs" / rel.name  # install.sh overwrites these two from docs/
            if s.is_file() and sha(s) != sha(p) and rel.name != "INDEX.md":
                drift.append(str(p.relative_to(repo)))
    own = [repo / ".claude" / d for d in ("hooks", "scripts", "perun-rules")] if repo == home.resolve() else [repo]
    for p in (p for d in own if d.is_dir() for p in walk(d)):
        rel = p.relative_to(repo).parts
        if rel[0] in SKILL_HOSTS and len(rel) > 1 and rel[1] == "skills":
            continue
        if p.suffix in (".py", ".sh") and p.name in srcfiles and sha(p) not in srcfiles[p.name]:
            drift.append(str(p.relative_to(repo)) + " (forked copy)")
    for host in SKILL_HOSTS[1:]:  # non-symlink host copies must equal the canonical .claude copy (install.sh links them when it can)
        for d in sorted((repo / host / "skills").glob("*")) if (repo / host / "skills").is_dir() else ():
            c = repo / ".claude/skills" / d.name
            if d.is_symlink() and not d.exists():
                drift.append(f"{d.relative_to(repo)} (dangling symlink)")
            if d.is_symlink() or not d.is_dir() or not c.is_dir():
                continue
            h = lambda r: {str(p.relative_to(r)): sha(p) for p in walk(r)}
            if h(d) != h(c):
                drift.append(f"{d.relative_to(repo)} (differs from .claude copy)")
    add("WARN" if drift else "OK", "drifted copies", (f"{len(drift)} differ from checkout: " + ", ".join(sorted(drift)[:6]) + (" ..." if len(drift) > 6 else "")) if drift else "none")
    # janitor/scheduler
    names = [p for p in walk(repo, 4) if re.search(r"janitor|scheduler", p.name, re.I)]
    add("OK" if names else "INFO", "janitor/scheduler", f"found {names[0].relative_to(repo)}" if names else "none (optional add-on install does not ship: nothing runs Perun on a schedule)")
    # policy
    pol = [p for p in walk(repo, 3) if re.search(r"perun[-_]?policy.*\.(json|ya?ml|toml)$", p.name, re.I)]
    add("OK" if pol else "INFO", "policy file", f"found {pol[0].relative_to(repo)}" if pol else "none (optional; defaults apply, write one with install.sh --policy)")
    sys.path.append(str(SRC / ".claude/skills/deep-code-review/scripts"))
    import identity_gate
    if w := identity_gate.doctor_warn(repo):  # WARN-only row: nothing to say when the identity is fine or unknowable
        add("WARN", "commit identity", w)
    # sandbox probe: harmless checks; each failure names its exact fix. DCR_NO_PROBE=1 skips (tests, offline).
    if not os.environ.get("DCR_NO_PROBE"):
        sys.path.insert(0, str(SRC / ".claude/skills/agentic-delivery/scripts"))
        import sandbox_probe
        top = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
        isgit = bool(top) and os.path.realpath(top) == os.path.realpath(repo)  # a dir nested in a parent repo is not itself a repo
        items = [c for c in sandbox_probe.checks(repo) if c[0] != "git" or (isgit and repo.resolve() != home.resolve())]  # a global (~) or non-git target has no repo to probe
        for line in sandbox_probe.probe(items)[0][:-1]:
            st, _, rest = line.partition(" ")
            name, _, detail = rest.strip().partition(": ")
            add({"OK": "OK", "SKIP": "INFO"}.get(st, "WARN"), f"sandbox {name}", detail or "works")
    if not os.environ.get("DCR_NO_PROBE"):
        try:
            orph = orphan_dbs(subprocess.run(["ps", "-A", "-o", "pid=,command="], capture_output=True, text=True, timeout=10, check=True).stdout)
        except (OSError, subprocess.SubprocessError):
            add("INFO", "orphan dev DBs", "ps unreadable: not checked")
        else:
            add("WARN" if orph else "OK", "orphan dev DBs", (f"{len(orph)} DB server(s) run on a data dir that is gone ({', '.join(f'pid {p} {d}' for p, d in orph[:4])}). Stop them yourself, nothing was killed: kill -TERM {' '.join(str(p) for p, _ in orph)}") if orph else "none")
    try:
        mx, mgb = int(os.environ.get("PERUN_WT_MAX", 20)), int(os.environ.get("PERUN_WT_MAX_GB", 20))
    except ValueError:
        mx, mgb = 20, 20
    try:
        inside, outside = lane_worktrees(repo)
        for label, paths in (("lane worktrees in repo", inside), ("lane worktrees out of tree", outside)):
            if not paths:
                continue
            kb, full = _du(paths, 0 if os.environ.get("DCR_NO_PROBE") else 30)
            big = len(paths) > mx or (kb or 0) > mgb * 1048576
            size = "" if kb is None else f", {'at least ' if not full else ''}{kb / 1048576:.1f} GB"
            hint = (" (file watchers such as fseventsd scan all of it). Create lanes outside it with .claude/skills/agentic-delivery/scripts/lane_worktree.sh and remove finished ones: git worktree remove <path>" if "in repo" in label else ". Remove finished ones: git worktree remove <path>") if big else ""
            add("WARN" if big else "OK", label, f"{len(paths)} worktree(s){size}{hint}")
    except (OSError, subprocess.SubprocessError, TypeError, AttributeError):
        add("INFO", "lane worktrees", "git worktree list failed: not checked")
    # host free space is a host probe like the du above: under DCR_NO_PROBE (tests, offline) it must not move the exit code
    st, detail = ("INFO", "not checked (DCR_NO_PROBE set)") if os.environ.get("DCR_NO_PROBE") else disk_free(repo)
    add(st, "disk free", detail)
    st, detail = review_scanners(repo)
    add(st, "review scanners", detail)
    st, detail = ("INFO", "NOT CHECKED (DCR_NO_PROBE set; it needs the network)") if os.environ.get("DCR_NO_PROBE") else leftover_branches(repo)
    add(st, "leftover branches", detail)
    return rows


def leftover_branches(repo, remote="origin"):
    """(status, detail) listing the branches on `remote` that no open pull request uses as head or base (default branch
    left out): the count, then the 20 oldest, each with the age of its last commit and the command that would delete it.
    Read-only: `git ls-remote`, `gh pr list` (or $GH) and `git log` on local objects; nothing is fetched or deleted
    (GIT_NO_LAZY_FETCH keeps a partial clone from loading a missing commit).
    A fork `remote`, no remote, no network, no gh, unreadable answer or 1000 open pull requests (the list may be cut) is INFO
    "NOT CHECKED", never OK. A found branch is INFO too: a lead, it never changes the exit code. A commit that is not
    in this clone has "age unknown" and sorts last; when no age is known the list is by name and says so."""
    limit, gh = 1000, os.environ.get("GH") or "gh"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1", "GIT_NO_LAZY_FETCH": "1"}
    run = lambda *c: subprocess.run(c, cwd=str(repo), env=env, capture_output=True, text=True, errors="replace",
                                    timeout=10, check=True).stdout
    unknown = lambda why: ("INFO", f"NOT CHECKED ({why}); this is not zero")
    if not shutil.which(gh):
        return unknown("the gh program was not found")
    try:
        url = run("git", "remote", "get-url", remote).strip()
        default, heads = None, {}
        for line in run("git", "ls-remote", "--symref", remote, "HEAD", "refs/heads/*").splitlines():
            val, _, ref = line.partition("\t")
            if val.startswith("ref: refs/heads/") and ref == "HEAD":
                default = val[len("ref: refs/heads/"):]
            elif ref.startswith("refs/heads/"):
                heads[ref[len("refs/heads/"):]] = val
        if default is None:
            return unknown(f"the default branch of {remote} is not known")
        if json.loads(run(gh, "repo", "view", url, "--json", "isFork"))["isFork"]:
            return unknown(f"{remote} is a fork; its branches may have pull requests in the parent repository")
        prs = json.loads(run(gh, "pr", "list", "--repo", url, "--state", "open", "--limit", str(limit),
                             "--json", "headRefName,baseRefName,isCrossRepository"))
        if len(prs) >= limit:
            return unknown(f"{limit} or more open pull requests")
        used = {default} | {p["baseRefName"] for p in prs} | {p["headRefName"] for p in prs if not p["isCrossRepository"]}
        left = [n for n in heads if n not in used]
        stamps = dict(l.split() for l in run("git", "log", "--no-walk", "--ignore-missing", "--format=%H %ct",
                                             *[heads[n] for n in left]).splitlines()) if left else {}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as e:
        cmd = getattr(e, "cmd", None)
        return unknown(f"{' '.join(cmd[:2])} failed" if cmd else f"unreadable answer: {type(e).__name__}")
    if not left:
        return "OK", f"every branch on {remote} besides {default} has an open pull request"
    left.sort(key=lambda n: (heads[n] not in stamps, int(stamps.get(heads[n], 0)), n))
    age = lambda n: f"{max(0, int(time.time()) - int(stamps[heads[n]])) // 86400} days" if heads[n] in stamps else "age unknown"
    return "INFO", "\n".join(
        [f"{len(left)} branch(es) on {remote} without an open pull request. "
         + (f"Oldest {min(20, len(left))} by last commit " if any(heads[n] in stamps for n in left)
            else f"First {min(20, len(left))} by name; their ages are unknown (commits not in this clone) ")
         + "(nothing was deleted; read a branch before you delete it; tag a plan commit prereg/<name> first):"]
        + [f"      {age(n)}  {n}  ->  git push {shlex.quote(remote)} --delete {shlex.quote('refs/heads/' + n)}" for n in left[:20]])


def lane_worktrees(repo):
    """([in-repo paths], [out-of-tree paths]) of this repo's linked worktrees. In-repo = inside `repo` (what file watchers
    scan); out-of-tree = under the lane root (PERUN_WT_ROOT, default ${XDG_CACHE_HOME:-~/.cache}/perun-wt). The main
    checkout and a bare repo's own entry are skipped by path, not by position."""
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=30).stdout.strip()
    common = os.path.realpath(os.path.join(str(repo), g("rev-parse", "--git-common-dir")))
    main = os.path.dirname(common) if os.path.basename(common) == ".git" else common
    root = os.path.realpath(os.environ.get("PERUN_WT_ROOT") or os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "perun-wt"))
    wts = [os.path.realpath(b.splitlines()[0][9:]) for b in g("worktree", "list", "--porcelain").split("\n\n") if b.startswith("worktree ") and "\nbare" not in b]
    wts = [w for w in wts if w != main]
    here = os.path.realpath(repo)
    return [w for w in wts if w.startswith(here + os.sep)], [w for w in wts if w.startswith(root + os.sep)]


def _du(paths, budget):
    """(kilobytes, complete) summed over `du -sk` per path within `budget` seconds in all; (None, False) when budget is 0."""
    import time
    end, kb = time.time() + budget, 0
    for w in paths:
        left = end - time.time()
        if left <= 0:
            return (kb if kb else None), False
        try:
            kb += int(subprocess.run(["du", "-sk", w], capture_output=True, text=True, timeout=left).stdout.split()[0])
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            return (kb if kb else None), False
    return kb, True


def advice(repo, home, full=False):
    """The advisory 'To run autonomously, add:' text, as one pointer line unless `full`; never raises (an advisor bug
    must not break the doctor)."""
    sys.path.insert(0, str(SRC / ".claude/skills/agentic-delivery/scripts"))
    try:
        import sandbox_preflight
        text = sandbox_preflight.advise(repo, home)
        if full or not text.startswith("To run autonomously, add"):
            return text
        return ("To see which permissions an autonomous run needs (prints only, writes nothing): "
                f"python3 {SRC}/scripts/perun_doctor.py {shlex.quote(str(repo))} --advice")
    except Exception as e:  # noqa: BLE001
        return f"To run autonomously: advice unavailable ({type(e).__name__})"


def show(rows):
    w = max(len(r[1]) for r in rows)
    for s, c, d in rows:
        print(f"{s:<5} {c:<{w}}  {d}")


FIXABLE = {"installed version", "install record", "hook files exist", "hooks wired", "drifted copies"}
# stale or broken states that --fix does not repair: they still mean exit 1
BROKEN_ONLY = {"global copy", "stale local skills", "plugin copy", "hook paths"}


def broken(rows):
    """True when the install itself is wrong: any FAIL row, or a WARN that a reinstall repairs (FIXABLE) or that names a stale or broken state (BROKEN_ONLY). Else advice."""
    return any(s == "FAIL" or (s == "WARN" and c in FIXABLE | BROKEN_ONLY) for s, c, _ in rows)


def verdict(rows, repo):
    """One plain-English line: 'Healthy' or 'N things need attention: run X' (X is the fix command when one exists)."""
    bad = [r for r in rows if r[0] in ("WARN", "FAIL")]
    if not bad:
        if any(r[1] == "home hooks" and "--global-guards" in r[2] for r in rows):  # the row names the option until it is used
            return "Healthy, but the guards of this home install run only in sessions started in the home folder."
        return "Healthy: nothing needs attention."
    n = len(bad)
    todo = (f"run python3 {SRC}/scripts/perun_doctor.py {repo} --fix" if any(r[1] in FIXABLE for r in bad)
            else "see the WARN/FAIL rows below and add what is missing")
    kind = ("The install is broken or out of date (exit 1)." if broken(bad)
            else "This is advice only, the install works (exit 0).")
    return f"{n} thing{'s' if n != 1 else ''} need{'' if n != 1 else 's'} attention: {todo}. {kind}"


def default_on_preview(repo):
    """Lines describing what the default-on operating layer would add when old flags are replayed."""
    flags = flag_words(repo)
    if not ({"--with-delivery", "--full"} & set(flags)) or {"--no-operating-layer", "--with-operating-layer", "--apply-operating-layer"} & set(flags):
        return []
    t = json.loads((SRC / ".claude/skills/agentic-delivery/templates/operating-layer.settings.json").read_text())
    cfg = repo / ".claude/settings.local.json"
    try:
        has_model = "model" in json.loads(cfg.read_text())
    except (OSError, ValueError):
        has_model = False
    return ["Default-on operating layer: replaying your old flags will ALSO write to .claude/settings.local.json (backup saved as .bak.<timestamp>):",
            "  hooks: " + ", ".join(sorted(t["hooks"])) + " (placeholder-matcher entries skipped)",
            "  env: " + ", ".join(t["env"]),
            "  model: " + ("your existing model kept" if has_model else "sonnet (you have none)"),
            "  opt out instead: add --no-operating-layer to .claude/.dcr-install-flags"]


def confirmed(yes):
    if yes:
        print("warning: --yes given, applying without an interactive confirmation", file=sys.stderr)
        return True
    if not sys.stdin.isatty():
        print("error: --fix needs a TTY to confirm (type yes) or --yes; nothing changed", file=sys.stderr)
        return False
    return input("Apply this plan? Type yes: ").strip() == "yes"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--fix", action="store_true")
    ap.add_argument("--advice", action="store_true", help="also print the permissions list for autonomous runs")
    ap.add_argument("--yes", action="store_true", help="with --fix: skip the typed confirmation (prints a warning)")
    ap.add_argument("--home", default=str(Path.home()))
    ap.add_argument("--branches", action="store_true", help="only list remote branches without an open pull request")
    ap.add_argument("--branches-warning", action="store_true", help="only one warning line with their count; silent at zero; exit 0")
    ap.add_argument("--remote", default="origin", help="remote that --branches and --branches-warning read (default origin)")
    a = ap.parse_args(argv)
    repo, home = Path(a.repo).resolve(), Path(a.home)
    if a.branches:
        print(leftover_branches(repo, a.remote)[1])
        return 0
    if a.branches_warning:
        st, detail = leftover_branches(repo, a.remote)
        if detail.startswith("NOT CHECKED"):
            print(f"warning: branches without an open pull request {detail}")
        elif st != "OK":
            where = "" if a.remote == "origin" else f" --remote {shlex.quote(a.remote)}"
            print(f"warning: {detail.split('. ')[0]}; list them: python3 scripts/perun_doctor.py --branches{where}")
        return 0
    rows = check(repo, home)
    print(verdict(rows, repo), "\n", sep="")
    show(rows)
    print("\n" + advice(repo, home, a.advice))
    bad = [r for r in rows if r[0] in ("WARN", "FAIL")]
    if a.fix and bad:
        if not any(r[1] in FIXABLE for r in bad):
            print("\nNothing here a reinstall fixes (see each WARN row).")
            return int(broken(bad))
        print(f"\nPlan: bash {SRC}/scripts/update-installed.sh {repo}  (replays .claude/.dcr-install-flags; "
              "existing skills move to <host>/skill-backups/; loose forks and the global copy are left alone)")
        print("\n".join(default_on_preview(repo)))
        if not confirmed(a.yes):
            return 2
        r = subprocess.run(["bash", str(SRC / "scripts/update-installed.sh"), str(repo)], env={**os.environ, "DCR_NO_PULL": "1"})
        if r.returncode != 0:
            print(f"error: update-installed.sh failed (exit {r.returncode}); repo may be partly updated, see skill-backups", file=sys.stderr)
            return 2
        print("\nAfter fix:")
        rows = check(repo, home)
        print(verdict(rows, repo), "\n", sep="")
        show(rows)
        bad = [r for r in rows if r[0] in ("WARN", "FAIL")]
    return int(broken(bad))


if __name__ == "__main__":
    sys.exit(main())
