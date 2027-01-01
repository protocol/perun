#!/usr/bin/env python3
"""sandbox_probe.py: first-run check that an agent can work autonomously inside the sandbox.

Usage: python3 sandbox_probe.py [REPO] [--verdict-only]

Runs nine harmless checks (git status in REPO, `import ssl`, an HTTPS HEAD to github.com,
binding 127.0.0.1:0, writing a temp file under ~/.cache, plus runtime probes for gh, a headless
Chromium launch, a Postgres client connect and tsx) and prints one line per check;
a NOTE line names a common command form that this shell breaks and the form that works (no failure: exit 0);
each failure gets a plain-English cause and the exact fix (a settings key or a
`/sandbox exclude` entry; the tool probes name the matching sandbox_preflight.py RISKS rule).
A tool probe prints SKIP, not FAIL, when the tool is absent or the result is not a sandbox block
(nothing is installed; tsx comes only from PATH or REPO/node_modules/.bin).
The last line is the verdict. Nothing is deleted or killed: the ~/.cache file is a
self-removing tempfile, the socket is closed at once.
Run it from a Claude Code Bash call to test the sandbox itself; from a plain terminal it
only tests that shell. Exit 0 = no failure (SKIPs allowed), 1 = at least one failure.
"""
import os, re, shutil, signal, socket, subprocess, sys, tempfile
from pathlib import Path


class Skip(Exception):
    """Raised by a probe that cannot judge the sandbox (tool absent, or a failure that is not a block)."""


def _run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=15, check=False)
    if r.returncode:
        raise RuntimeError(f"exit {r.returncode}")


def _exec(cmd, env=None):
    """Run cmd in its own session with a 20 s bound; on timeout kill the whole group, then re-raise."""
    with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                          env={**os.environ, **(env or {})}, start_new_session=True) as p:
        try:
            _, err = p.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            raise
    return subprocess.CompletedProcess(cmd, p.returncode, "", err)


def _tool(cmd, block=None, env=None):
    """Run a tool probe. Absent tool -> Skip. Exit 0 -> pass. Non-zero: with `block` (regex on stderr) only a
    match fails and anything else is Skip (not logged in, no server: not a sandbox block); without it, any
    non-zero exit or timeout fails. Exit 126/127 (cannot execute, missing interpreter) is Skip. On timeout the
    whole process group is killed (a browser forks helpers) and TimeoutExpired reaches probe() as FAIL."""
    if not cmd[0] or not (shutil.which(cmd[0]) or os.path.isfile(cmd[0])):
        raise Skip("not installed")
    r = _exec(cmd, env)
    if not r.returncode:
        return
    if r.returncode in (126, 127):
        raise Skip(f"cannot execute (exit {r.returncode})")
    if block and not re.search(block, r.stderr, re.I):
        raise Skip("failed for a reason that is not a sandbox block")
    raise RuntimeError(f"exit {r.returncode}")


def _chromium():
    names = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome")
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    exe = next((n for n in names if shutil.which(n)), mac if os.path.isfile(mac) else None)
    with tempfile.TemporaryDirectory(prefix="perun-probe-chrome-") as prof:  # never the user's real profile
        _tool([exe, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--dump-dom", "about:blank"],
              block=r"operation not permitted|bootstrap_check_in|MachPortRendezvous|mach_port|xpc")


def _tsx(repo):
    local = Path(repo) / "node_modules" / ".bin" / "tsx"
    exe = shutil.which("tsx") or (str(local) if local.is_file() else None)
    _tool([exe, "-e", "process.exit(0)"], block=r"EPERM|operation not permitted")


def _bind():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))


def _cache_write():
    d = Path.home() / ".cache"
    d.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=d, prefix="perun-probe-"):
        pass


def _gh_fix(repo):
    """The gh fix text. When the settings we can read already list a gh exclusion, say so: a script cannot use that
    exclusion, so repeating the entry would send the reader in a circle. Unreadable settings give the default text."""
    default = 'add "gh *" to sandbox.excludedCommands (sandbox_preflight.py rule: gh)'
    try:
        import sandbox_preflight as sp  # sibling module
        listed = sp._covers(sp._effective(Path(repo), Path.home())["exclude"], "gh *")
    except Exception:  # noqa: BLE001 - settings unreadable: keep the default advice
        return default
    return ("gh is listed in excludedCommands, but a script cannot use that exclusion; run `gh api rate_limit` as its own "
            "command. If that passes, run gh that way; if it fails, the exclusion is not working") if listed else default


def checks(repo):
    """(name, callable that raises on failure, plain-English cause, exact fix) for each probe."""
    return [
        ("git", lambda: _run(["git", "--no-optional-locks", "status", "--porcelain"], cwd=repo), "git cannot run in this repo",
         "run the failing git command yourself with the ! prefix (protected paths such as .claude/skills stay write-denied)"),
        ("python-ssl", lambda: _run([sys.executable, "-c", "import ssl"]), "python3 has no working ssl module",
         "reinstall python3 with OpenSSL support (not a sandbox setting)"),
        ("network", lambda: _run(["curl", "-sI", "-m", "10", "-o", os.devnull, "https://github.com"]),
         "HTTPS to github.com is blocked", 'add "github.com" to sandbox.network.allowedDomains'),
        ("local-bind", _bind, "dev servers cannot listen on localhost", "set sandbox.network.allowLocalBinding: true"),
        ("cache-write", _cache_write, "package managers cannot write their cache in ~/.cache",
         'add "~/.cache" to sandbox.filesystem.allowWrite'),
        ("gh", lambda: _tool(["gh", "api", "rate_limit"], block=r"x509|OSStatus|certificate verif|tls handshake|\": forbidden"),
         "gh fails TLS verification under macOS Seatbelt, or the sandbox proxy refuses its API host",
         _gh_fix(repo)),
        ("chromium", _chromium, "headless Chromium cannot launch (it needs macOS XPC/Mach services)",
         'add the browser command you run (for example "playwright *") to sandbox.excludedCommands (sandbox_preflight.py rule: browser)'),
        ("postgres", lambda: _tool(["psql", "-h", "127.0.0.1", "-w", "-c", "select 1"], block=r"not permitted|failed: permission denied",
                                    env={"PGCONNECT_TIMEOUT": "5"}),
         "the Postgres client cannot open its own TCP connection",
         'add the database command you run (for example "psql *") to sandbox.excludedCommands (sandbox_preflight.py rule: db)'),
        ("tsx", lambda: _tsx(repo), "tsx cannot open its Unix-socket IPC pipe",
         'add the tsx command you run (for example "tsx *") to sandbox.excludedCommands (sandbox_preflight.py rule: tsx)'),
    ]


def _sh(line):
    """Run one bash line with stderr in a pipe, as a test runner that captures output does; raise when it fails, Skip when a program is missing."""
    code = _exec(["bash", "-c", line]).returncode
    if code:
        raise Skip("not installed") if code == 127 else RuntimeError(line)


def _joined():
    """Write to the path that code gets by joining $TMPDIR and a name without a slash (the file removes itself)."""
    folder, start = os.path.split(os.environ.get("TMPDIR") or "/tmp/")
    with tempfile.NamedTemporaryFile(dir=folder or ".", prefix=start + "perun-probe-"):
        pass


def notes():
    """(name, callable that raises when the form is broken here, what breaks, the form that works). Changing the command is
    cheaper than opening the sandbox for it; each can fail hundreds of correct tests at once."""
    return [
        ("temp-default", lambda: _sh("mktemp -u"), "`mktemp` without a template uses the system's own temp folder, which is blocked", 'mktemp "${TMPDIR:-/tmp}/x.XXXXXX"'),
        ("temp-slash", _joined, "$TMPDIR has no slash at its end, so code that joins $TMPDIR and a name leaves the temp folder", 'TMPDIR="$TMPDIR/" <test command>'),
        ("diff-pipe", lambda: _sh("diff <(echo a) <(echo a)"), "`diff` cannot read a pipe (`diff <(...) <(...)`, `... | diff -`)", "git diff --no-index <(...) <(...) (a recent git), or two files"),
        ("stderr-path", lambda: _sh("echo a > /dev/stderr"), "/dev/stderr cannot be opened as a file while the output is captured", ">&2"),
        ("ps", lambda: _sh("ps"), "`ps` is blocked, so code that lists processes fails", "skip that test in the sandbox"),
    ]


def probe(items, forms=()):
    """Run each check; return (lines, failures). A check fails on any exception (timeouts included) except Skip,
    which prints a SKIP line and counts as neither pass nor failure. A broken entry of `forms` (see notes()) prints a NOTE line and is no failure."""
    lines, bad, skipped, failed = [], 0, 0, []
    for name, fn, cause, fix in items:
        try:
            fn()
            lines.append(f"OK    {name}")
        except Skip as e:
            skipped += 1
            lines.append(f"SKIP  {name}: {e}")
        except Exception:  # noqa: BLE001 - any failure is reported, never raised
            bad += 1
            lines.append(f"FAIL  {name}: {cause}. Fix: {fix}")
            failed.append(f"{name} ({cause})")
    told = len(lines)
    for name, fn, cause, use in forms:
        try:
            fn()
        except Skip:
            continue
        except Exception:  # noqa: BLE001 - reported, never raised
            lines.append(f"NOTE  {name}: {cause}. Use: {use}")
    told = len(lines) - told
    n = len(items)
    note = (f", {skipped} skipped" if skipped else "") + (f", {told} notes" if told else "")
    lines.append(f"sandbox probe: {n - skipped}/{n - skipped} checks passed{note} in this shell (run it from an agent session to test the agent sandbox)" if not bad
                 else f"sandbox probe: {bad} of {n} checks failed; run python3 {Path(__file__).resolve()} for the fixes. Failed: {'; '.join(failed)}")
    return lines, bad


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    repo = next((a for a in argv if not a.startswith("-")), ".")
    lines, bad = probe(checks(repo), notes())
    if bad:  # above the verdict, which stays last
        lines.insert(-1, f"NOTE  a project check these block: the person can run it, see python3 {Path(__file__).with_name('check_runner.py')} -h")
    print("\n".join(lines[-1:] if "--verdict-only" in argv else lines))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
