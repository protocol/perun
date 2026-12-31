#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=agent sessions file issues faster than they close them; gate filing at intake, review=2027-01-30
"""L1 issue-intake gate: the one way an agent files a GitHub issue.

  issue_gate.py file --title T --body-file F --priority P0..P3 --area A [--severity critical|high|medium|low|nit]
  issue_gate.py queue          # print how many capped issues wait, then one title per line

`file` runs `gh issue create` (labels: the priority and `area:A`) only after these checks, in order:
  1. --area must match ^[A-Za-z0-9_.-]+$ (exit 2); severity low or nit is refused: "fold into the next PR" (exit 1).
  2. dedupe: `file_finding.py` (next to this file) on the title, which searches open AND closed issues and recent PRs, so a
     closed issue is a regression to reopen, not a new filing. A match is refused (exit 1); a failed search fails closed (exit 2).
     What this gate filed in the last hour is compared as well, in case GitHub's search does not list it yet.
  3. cap, under an flock on `<state>/lock`: 3 agent-filed issues per UTC day; critical/high is exempt. An over-cap issue is
     appended to the queue (title, body, priority, area, severity) instead of filed (exit 3). Otherwise a reservation row is
     written, then the issue is created; if create fails (gh missing, timeout, error) the row is marked failed, so it is not
     counted, and the exit is 2 with a one-line reason. A create that succeeds without exactly one issue address on the host gh
     uses is reported as not confirmed (exit 2), stays counted and is not recorded as filed; a queued one moves to issue-dropped.jsonl. A missing label retries once with no labels and the priority and area
     put in the body (zero setup in a repo without those labels).
Before those checks on the title, body and area: a match in the repository's privacy list (.banlist.txt, .banlist.local.txt) is
refused, never queued, and the reason names the line, not the text (exit 1); a list that cannot be read refuses too (exit 2). So is
a critical or high security finding (an area that names security: `sec`, `security`, `appsec`, `secrets`) unless GitHub says the
repository is private or internal.
Each `file` call first files what waits in the queue for the same repository, oldest first, under the same lock, checks and cap: a
duplicate moves to issue-dropped.jsonl, a privacy match, an unreadable row or a row for another repository stays, and a failed
search or create stops and keeps the rest. It reports on stderr and does not change the exit code of the call.

Exit 0 = filed (URL printed). No --severity counts as medium.

State dir: $PERUN_DIR, else `<git-common-dir>/perun-issue-gate` (shared by every worktree of a clone), else `.perun` outside git.
Files: issue-filed.jsonl (reservations), issue-queue.jsonl, issue-dropped.jsonl, lock; corrupt lines are skipped.
Side effects: runs file_finding.py and `gh issue create` with env PERUN_ISSUE_GATE=1, the marker finding_guard.py (the PreToolUse
hook that blocks a raw `gh issue create`) accepts; writes the state files.
"""
import argparse
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CAP = 3
EXEMPT = ("critical", "high")
UNCONFIRMED = "`gh issue create` gave no single issue address, so nothing is recorded as filed. Look in the repository before filing it again."
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import file_finding as ff  # noqa: E402  (what counts as the same title)
import privacy_guard as pg  # noqa: E402  (the banlist rule lives there, once)


def _state():
    if os.environ.get("PERUN_DIR"):
        return Path(os.environ["PERUN_DIR"])
    try:
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            return (Path.cwd() / r.stdout.strip()).resolve() / "perun-issue-gate"  # relative output is against the cwd
    except (OSError, subprocess.TimeoutExpired):
        pass
    return Path(".perun")


def _append(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(row) + "\n")


def _lines(path):
    out = []
    try:
        for x in path.read_text().splitlines():
            try:
                out.append(json.loads(x))
            except ValueError:
                pass  # corrupt line: skip, never crash the gate
    except OSError:
        pass
    return out


def _why(e):
    """One line for an error. A timeout names only the tool: its arguments can hold the privacy list."""
    return f"{e.cmd[0]} timed out" if isinstance(e, subprocess.TimeoutExpired) else str(e).splitlines()[0]


def _leaks(a, body):
    """Where the text matches the repository's banlist: "title", "area" (sent as a label or a body line) and "body line N"; the
    matched text is never returned. Raises when the list cannot be read."""
    pats = pg.patterns(os.getcwd(), strict=True)
    return [k for k in ("title", "area") if pg.scan(getattr(a, k), pats)] + [f"body line {n}" for n in sorted({n for n, _ in pg.scan(body, pats)})]


def _target():
    """`owner/name` of the repository an issue goes to from here: $GH_REPO, else `origin`; "" when there is none."""
    url = os.environ.get("GH_REPO") or pg._git(os.getcwd(), "remote", "get-url", "origin")
    return "/".join(re.split("[/:]", re.sub(r"(\.git)?/?$", "", url.lower()))[-2:])


def _public():
    """True unless GitHub says that the repository is private or internal; an unreadable answer counts as public."""
    try:
        repo = list(filter(None, [os.environ.get("GH_REPO")]))  # `gh issue create` follows it, `gh repo view` only when it is named
        r = subprocess.run(["gh", "repo", "view", *repo, "--json", "visibility", "--jq", ".visibility"], capture_output=True, text=True, timeout=30)
        return r.stdout.strip().lower() not in ("private", "internal")
    except (OSError, subprocess.TimeoutExpired):
        return True


def _create(a, body_file, labels):
    cmd = ["gh", "issue", "create", "--title", a.title, "--body-file", body_file]
    for lb in labels:
        cmd += ["--label", lb]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60, env={**os.environ, "PERUN_ISSUE_GATE": "1"})


def _confirmed(out):
    """True when `out` is exactly one issue address on a host gh uses; with $GH_REPO, of that repository. The same rule is in
    contribution/scripts/share_learning.py (main); the two skills install separately, so change both."""
    repo, hosts = os.environ.get("GH_REPO", ""), [os.environ.get("GH_HOST") or "github.com"]
    if repo.count("/") == 2:
        host, repo = repo.split("/", 1)
        hosts = [host]
    elif not repo:  # gh picks the repository (a fork files upstream), on the host of one of the remotes
        hosts += re.findall(r"^\S+\s+(?:\w+://)?(?:[^@/\s]+@)?([^/:\s]+)[:/]", pg._git(os.getcwd(), "remote", "-v"), re.M)
    name = re.escape(repo) if repo else r"[^/\s]+/[^/\s]+"
    return bool(re.fullmatch(rf"https://(?:{'|'.join(map(re.escape, hosts))})/{name}/issues/[1-9][0-9]*", out, re.I))


def _recent(title, filed):
    """The issue ("title URL") this gate sent from here in the last hour that `title` repeats, or ""."""
    here = _target()
    return next((f"{x['title']} {x.get('url') or '(address not confirmed)'}" for x in _lines(filed)
                 if (x.get("url") or x.get("unconfirmed")) and x.get("repo") == here
                 and time.time_ns() - x["id"] < 3600 * 10**9 and ff.matches(title, [], x["title"])), "")


def _check(a, body, filed):
    """(exit code, reason) from the checks every issue passes, new or queued; (0, "") when it may be sent. Raises when it cannot check."""
    hits = _leaks(a, body)
    if hits:
        return 1, f"refused: the text matches the privacy list ({', '.join(hits[:5])}; matched text withheld); nothing sent."
    if a.severity in EXEMPT and re.search(r"sec(?:ur|ret|ops|[^a-z]|$)", a.area.lower()) and _public():
        return 1, "refused: a critical or high security finding does not belong in a public issue; use a private security advisory."
    twin = _recent(a.title, filed)
    if twin:
        return 1, f"refused: this gate sent a matching issue within the last hour; comment on it instead.\n{twin}"
    r = subprocess.run([sys.executable, str(HERE / "file_finding.py"), a.title], capture_output=True, text=True, timeout=180)
    if r.returncode == 1:
        return 1, "refused: a matching issue or PR exists; comment on or reopen it instead.\n" + r.stdout.strip()
    if r.returncode != 0:
        return 2, "issue_gate: duplicate search failed; nothing filed."
    return 0, ""


def _used(filed, today):
    """How many of today's (UTC) capped filings are taken; the caller holds the lock."""
    rows = _lines(filed)
    failed = {x.get("id") for x in rows if x.get("failed")}
    return sum(1 for x in rows if x.get("day") == today and not x.get("exempt") and x.get("id") not in failed)


def _send(a, body, filed, today):
    """(URL, ""), ("", "") when gh succeeded without a confirmed address, or ("", error): reserve, then `gh issue create` with exactly the checked body; the caller holds the lock."""
    rid = time.time_ns()
    _append(filed, {"id": rid, "day": today, "title": a.title, "exempt": a.severity in EXEMPT})
    tmps = []

    def create(text, labels):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as t:
            tmps.append(t.name)
            t.write(text)
        return _create(a, tmps[-1], labels)

    try:
        r = create(body, [a.priority, f"area:{a.area}"])
        if r.returncode != 0 and "label" in r.stderr.lower():
            r = create(f"Priority: {a.priority}\nArea: {a.area}\n\n{body}", [])
        err = "" if r.returncode == 0 else (r.stderr.strip().splitlines() or ["gh failed"])[-1]
    except (OSError, subprocess.TimeoutExpired) as e:
        r, err = None, _why(e)
    finally:
        for t in tmps:
            os.unlink(t)
    if err:
        _append(filed, {"id": rid, "failed": True})
        return "", err
    out = r.stdout.strip()
    url = out if _confirmed(out) else ""
    said = {"url": url} if url else {"unconfirmed": bool(out)}  # gh said something: _recent still holds a repeat
    _append(filed, {"id": rid, "title": a.title, "repo": _target(), **said})  # no `day`, so _used skips it
    if out and not url:
        print(f"issue_gate: gh answered {out[:200]!r}. If that is your company's GitHub, set GH_HOST to its host name for the next one.", file=sys.stderr)
    return url, ""


def _drain(sd):
    """File what waits in the queue for this repository, oldest first, while the cap allows; the caller holds the lock. A line leaves
    the queue only after it is filed or, as a duplicate, written to issue-dropped.jsonl."""
    queue, filed = sd / "issue-queue.jsonl", sd / "issue-filed.jsonl"
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    try:
        waiting = queue.read_text().splitlines()
    except (OSError, ValueError):  # absent, or not text: leave it
        return
    here = _target()
    old = None if os.environ.get("GH_REPO") or os.environ.get("PERUN_DIR") else here  # a row without `repo` belongs to the clone that holds the queue
    for line in list(waiting):
        if _used(filed, today) >= CAP:
            return
        try:
            row = json.loads(line)
            if not isinstance(row["body"], str):
                continue
            if row.get("repo", old) != here:
                print("queue: an entry stays queued. It was not queued for this repository.", file=sys.stderr)
                continue
            a = argparse.Namespace(**{k: row[k] for k in ("title", "priority", "area", "severity")})
            code, why = _check(a, row["body"], filed)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # not a row this gate wrote: leave it
        except (OSError, subprocess.TimeoutExpired) as e:
            code, why = 2, f"issue_gate: cannot check ({_why(e)})."
        if code == 2:
            print(f"queue: kept for later. {why}", file=sys.stderr)
            return
        if why.startswith("refused: the text matches"):
            print(f"queue: an entry stays queued. {why}", file=sys.stderr)
            continue
        if code == 0:
            url, err = _send(a, row["body"], filed, today)
            if err:
                print(f"queue: `gh issue create` failed ({err}); kept for later.", file=sys.stderr)
                return
            if url:
                print(f"queue: filed {url}", file=sys.stderr)
            else:
                _append(sd / "issue-dropped.jsonl", row)
                print(f"queue: not confirmed, moved to issue-dropped.jsonl: {a.title}\n{UNCONFIRMED}", file=sys.stderr)
        else:
            _append(sd / "issue-dropped.jsonl", row)
            print(f"queue: moved to issue-dropped.jsonl: {a.title}\n{why}", file=sys.stderr)
        waiting.remove(line)
        tmp = queue.with_suffix(".tmp")
        tmp.write_text("".join(x + "\n" for x in waiting))
        os.replace(tmp, queue)


def file_issue(a):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", a.area):
        print("issue_gate: --area must match ^[A-Za-z0-9_.-]+$; nothing filed.", file=sys.stderr)
        return 2
    sd = _state()
    if (sd / "issue-queue.jsonl").exists():
        with open(sd / "lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            _drain(sd)
    if a.severity in ("low", "nit"):
        print(f"refused: severity {a.severity} is not worth an issue; fold into the next PR.", file=sys.stderr)
        return 1
    filed = sd / "issue-filed.jsonl"
    try:
        body = Path(a.body_file).read_text()
        code, why = _check(a, body, filed)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:  # ValueError: the body is not UTF-8 text
        print(f"issue_gate: cannot check ({_why(e)}); nothing filed.", file=sys.stderr)
        return 2
    if code:
        print(why, file=sys.stderr)
        return code
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    sd.mkdir(parents=True, exist_ok=True)
    with open(sd / "lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if a.severity not in EXEMPT and _used(filed, today) >= CAP:
            _append(sd / "issue-queue.jsonl", {"title": a.title, "body": body, "priority": a.priority, "area": a.area, "severity": a.severity, "repo": _target()})
            print(f"queued: {CAP} agent-filed issues already today (UTC); see `issue_gate.py queue`.", file=sys.stderr)
            return 3
        url, err = _send(a, body, filed, today)
    if err:
        print(f"issue_gate: `gh issue create` failed ({err}); nothing filed.", file=sys.stderr)
        return 2
    if not url:
        print(f"issue_gate: not confirmed. {UNCONFIRMED}", file=sys.stderr)
        return 2
    print(url)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("file")
    f.add_argument("--title", required=True)
    f.add_argument("--body-file", required=True)
    f.add_argument("--priority", required=True, choices=("P0", "P1", "P2", "P3"))
    f.add_argument("--area", required=True)
    f.add_argument("--severity", default="medium", choices=("critical", "high", "medium", "low", "nit"))
    sub.add_parser("queue")
    a = p.parse_args(argv)
    if a.cmd == "queue":
        q = _lines(_state() / "issue-queue.jsonl")
        print(len(q))
        for x in q:
            print(x.get("title", ""))
        return 0
    try:
        return file_issue(a)
    except OSError as e:
        print(f"issue_gate: cannot use the state dir ({str(e).splitlines()[0]}); nothing filed.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
