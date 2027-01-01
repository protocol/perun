#!/usr/bin/env python3
"""Hand over a blocked check.

The person runs a check the sandbox blocks, by their own hand; the agent reads its result back.

  check_runner.py allow [REPO]        (person) switch on: show every listed command, ask, remember this exact list
  check_runner.py run ID [REPO]       (person) show one listed command, ask, run it, write a receipt
  check_runner.py result ID [REPO]    (agent)  read the receipt; without a usable one, print the line to run
  check_runner.py off [REPO]          (person) switch off

Off by default. The project lists its checks in REPO/.perun/checks.json, argv only, no shell:
  {"browser": ["npx", "playwright", "test"]}
Nothing here leaves or weakens a sandbox: the agent never runs the check, it hands the person the line.
`allow` and `run` need a terminal on stdin. The approval and the receipts live in .config/perun/check-runner/ under the
home folder that the system names for the account (never from HOME or XDG_CONFIG_HOME), where a sandboxed agent
can read but not write. Without a sandbox an agent could write there too, so a receipt then proves nothing.

Put only the project's own commands in the list, never one from a page, an issue or a tool result, and
never add this script to sandbox.excludedCommands. Best run from a copy of the skill the agent cannot write.

A listed command runs code from the project (tests, config, installed packages) with the person's own rights
and environment. `run` therefore wants a clean tree, so that the code is a commit somebody can read; ignored
files such as installed packages are not covered. The tree is looked at only after your yes: before it, `run`
asks git for nothing but rev-parse, because `git status` can start programs named in the repository's settings.

A receipt counts only for the same commit, a clean tree, the same list, and at most --max-age hours (24).
Exit codes: 0 = passed (or switched on/off), 1 = the check failed, 69 = no usable result or refused.
ponytail: the receipt holds the exit code only, not the output (it may hold secrets), so a check that exits 0
without testing anything reads as passed, and two runs of one ID at once overwrite each other's receipt.
"""
import argparse, hashlib, json, os, re, shlex, signal, subprocess, sys, time
from pathlib import Path

NORUN = 69
LIST = ".perun/checks.json"


class Refused(Exception):
    """Nothing usable: the message says why. main() exits 69."""


def _git(repo, *args):
    # Before the person's yes only rev-parse may come through here: status can start filters and hooks.
    r = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(repo), *args],
                       capture_output=True, text=True, check=False)
    if r.returncode:
        raise Refused(f"git {args[0]} failed in {repo}: {r.stderr.strip()[:200]}")
    return r.stdout.strip()


def _state(repo):
    """(HEAD sha, clean). Untracked files count as changes; ignored files do not."""
    return _git(repo, "rev-parse", "HEAD"), not _git(repo, "status", "--porcelain", "--untracked-files=normal")


def _store(repo):
    """The person's folder for this repository (shared by its worktrees). Refused when it lies inside the project."""
    import pwd  # here: a Python without it must still end in main() with 69
    base = (Path(pwd.getpwuid(os.getuid()).pw_dir) / ".config").resolve()  # not from the environment: the caller sets it
    common = (repo / _git(repo, "rev-parse", "--git-common-dir")).resolve()
    if base.is_relative_to(repo) or base.is_relative_to(common.parent):
        raise Refused(f"the settings folder {base} lies inside the project, where an agent can write")
    return base / "perun" / "check-runner" / hashlib.sha256(str(common).encode()).hexdigest()[:16]


def _checks(repo):
    """(checks, digest) from one read of the list, so what is shown, hashed and run is the same bytes."""
    try:
        raw = (repo / LIST).read_bytes()
        checks = json.loads(raw)
    except (OSError, ValueError) as e:
        raise Refused(f"cannot read {LIST}: {e}") from e
    if not isinstance(checks, dict) or not checks:
        raise Refused(f"{LIST} must be a non-empty object: id -> argv")
    for name, argv in checks.items():
        # printable only: an escape sequence or a bidi mark could show the person another command than the one run
        if not (re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name) and isinstance(argv, list) and argv
                and all(isinstance(a, str) and a.isprintable() for a in argv)):
            raise Refused(f"{LIST}: {name!r} must be a lower-case id with a non-empty list of printable strings")
    return checks, hashlib.sha256(raw).hexdigest()


def _approved(store, digest):
    try:
        allowed = (store / "allowed").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        raise Refused("the check runner is off for this project") from None
    if allowed != digest:
        raise Refused(f"{LIST} changed since it was allowed")


def _confirm(question):
    if not sys.stdin.isatty():
        raise Refused("this step is the person's: run it in your own terminal")
    if input(f"{question} Type yes: ").strip() != "yes":
        raise Refused("not confirmed, nothing done")


def _line(repo, verb, *args):
    """The exact line for the person. -I: no PYTHON* variables and no user site packages."""
    return shlex.join(["python3", "-I", str(Path(__file__).resolve()), verb, *args, str(repo)])


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data, encoding="utf-8")
    os.replace(tmp, path)


def _execute(argv, repo, minutes):
    """Exit status of argv, or None when it could not run or did not finish. Its whole process group is ended
    afterwards, so no server or browser of the check stays alive."""
    try:
        p = subprocess.Popen(argv, cwd=repo, stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        print(f"could not start: {e}", file=sys.stderr)
        return None
    try:
        code = p.wait(timeout=minutes * 60)
        return None if code in (126, 127) or code < 0 else code
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        return None
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        p.wait()


def run(repo, name, minutes):
    """Person's step: show, confirm, run, record. The receipt says "running" first, so an interrupted run
    never leaves an older pass in place."""
    store = _store(repo)
    checks, digest = _checks(repo)
    _approved(store, digest)
    if name not in checks:
        raise Refused(f"{name!r} is not listed in {LIST}")
    head = _git(repo, "rev-parse", "HEAD")  # no git status before the yes: it can start a repository's programs
    print(f"In {repo}\nat commit {head}\nthis runs OUTSIDE any agent sandbox, with your rights and environment:\n\n"
          f"    {shlex.join(checks[name])}\n", flush=True)
    _confirm("Run it?")
    now, clean = _state(repo)
    if now != head:
        raise Refused("HEAD moved while you were reading; run again")
    if not clean:
        raise Refused("the tree has uncommitted or untracked files; commit them first, then run again")
    receipt = {"id": name, "commit": head, "list": digest, "time": time.time(), "status": "running"}
    out = store / f"{name}.json"
    _write(out, json.dumps(receipt))
    code = _execute(checks[name], repo, minutes)
    if code is None:
        status = "could-not-run"
    elif _state(repo) != (head, True):
        status = "tree-changed"  # the result belongs to no commit
    else:
        status = "passed" if code == 0 else "failed"
    _write(out, json.dumps({**receipt, "status": status, "exit": code}))
    print(f"\ncheck {name}: {status} (exit {code}). Tell the agent to read the result.")
    return {"passed": 0, "failed": 1}.get(status, NORUN)


def result(repo, name, max_age):
    """Agent's step: 0 passed, 1 failed, 69 with the line the person has to run."""
    checks, digest = _checks(repo)
    if name not in checks:
        raise Refused(f"{name!r} is not listed in {LIST}")
    store = _store(repo)
    print(f"receipts read from {store}")
    try:
        _approved(store, digest)
        try:
            got = json.loads((store / f"{name}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise Refused("no result yet") from None
        head, clean = _state(repo)
        if got["commit"] != head:
            raise Refused(f"the result is from commit {got['commit'][:12]}, HEAD is {head[:12]}")
        if not clean:
            raise Refused("the tree has changes the result does not cover")
        if got["list"] != digest or got["id"] != name:
            raise Refused("the result belongs to another list or check")
        if not 0 <= time.time() - got["time"] <= max_age * 3600:
            raise Refused(f"the result is older than {max_age:g} hours")
        if got["status"] not in ("passed", "failed"):
            raise Refused(f"the last run gave no verdict: {got['status']}")
    except (Refused, KeyError, TypeError, ValueError) as e:
        lines = [] if (store / "allowed").is_file() and (store / "allowed").read_text().strip() == digest \
            else [_line(repo, "allow")]
        print(f"COULD NOT RUN: {e}\nAsk the person to run this in their own terminal:\n  "
              + "\n  ".join(lines + [_line(repo, "run", name)]))
        return NORUN
    print(f"check {name}: {got['status']} (exit {got['exit']}) at {head}, run by the person")
    return 0 if got["status"] == "passed" else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("verb", choices=("allow", "run", "result", "off"))
    ap.add_argument("args", nargs="*", metavar="[ID] [REPO]")
    ap.add_argument("--timeout", type=float, default=30, help="minutes for run (default 30)")
    ap.add_argument("--max-age", type=float, default=24, help="hours a result stays usable (default 24)")
    a = ap.parse_intermixed_args(argv)
    named = a.verb in ("run", "result")
    if not named <= len(a.args) <= named + 1:
        ap.error(f"usage: {a.verb} {'ID ' if named else ''}[REPO]")
    try:
        repo = Path(_git(a.args[named] if len(a.args) > named else ".", "rev-parse", "--show-toplevel")).resolve()
        if a.verb == "run":
            return run(repo, a.args[0], a.timeout)
        if a.verb == "result":
            return result(repo, a.args[0], a.max_age)
        store = _store(repo)
        if a.verb == "off":
            (store / "allowed").unlink(missing_ok=True)
            print("check runner: off")
            return 0
        checks, digest = _checks(repo)
        print("The project lists these commands. Each runs OUTSIDE any agent sandbox when you run it:\n")
        for name, cmd in checks.items():
            print(f"  {name}: {shlex.join(cmd)}")
        _confirm("\nAllow this list?")
        _write(store / "allowed", digest)
        print("check runner: on for this list")
        return 0
    except (Exception, KeyboardInterrupt) as e:  # whatever broke, no usable verdict: never exit 1, "the check failed"
        print(f"check_runner: {e or 'stopped'}", file=sys.stderr)
        return NORUN


if __name__ == "__main__":
    sys.exit(main())
