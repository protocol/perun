#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=stop a lane that woke in the shared main checkout (its worktree was removed) from writing there, review=2027-01-30
"""lane_cwd_guard.py — PreToolUse(Edit|Write|MultiEdit|NotebookEdit|Bash) hook: a lane never writes in the main checkout.

A finished isolated lane that made no changes loses its worktree; resumed with a message, it wakes in the parent's
shared checkout and can stage or edit files there. A call carrying `agent_id` (the host sends it only inside a subagent;
the main session has none and is never checked) records, per agent_id, the last `cwd` that sat in a LINKED worktree
(an empty file under LANE_CWD_GUARD_STATE_DIR, default <tempdir>/claude-lane-cwd, mode 0700, opened O_NOFOLLOW; files older than 7 days are pruned; a state dir that is a symlink or not owned by this user is ignored: no record, no deny). A call
is denied only when its agent has such a record AND the write target is a main checkout, so a subagent that never
worked in a worktree (a reviewer, an explorer) is never denied. Target: the directory of an edit tool's `file_path`
(a relative path is joined with the payload `cwd`), or, for a Bash command with a `git`, `/path/git` or `env K=V git` segment (split on `&&`, `||`, `;`, `|`, newline; a heredoc body is not parsed; a `( )` subshell's `cd` does not leak) that runs
`add|commit|stash|reset|checkout|switch|restore|rm|mv|apply`, the `git -C <dir>` or `cd <dir> &&` directory, else
`cwd` (`git -c k=v` is skipped; `stash list|show` is read-only; an unparseable command is allowed). Checkout kind
comes from the nearest `.git`: a directory is the main checkout, a file whose gitdir has `/worktrees/` is linked;
submodules (`/modules/`), bare repos and paths outside any repo are neither and are allowed. The deny is JSON
`permissionDecision: "deny"` on stdout with exit 0, never exit 2; anything unreadable fails open. The reason tells the
lane to hand back and ask for a fresh lane with a new worktree (`lane_worktree.sh <name>`).
`PERUN_LANE_CWD_GUARD=off` disables it. Best effort, not a security boundary: `bash -c`, if/then, and
`sudo`/`xargs`/`command`/`time` wrappers are not parsed and fail open. Known limit: a lane resumed under a new agent_id has no record and is not
denied.
"""
import json
import os
import re
import shlex
import stat
import sys
import tempfile
import time

WRITE = {"add", "commit", "stash", "reset", "checkout", "restore", "rm", "mv", "apply", "switch"}
PRUNE_DAYS = 7
REASON = ("BLOCKED: this lane worked in a linked worktree but now writes in the shared main checkout ({d}); its own "
          "worktree may have been removed when it ended. Do not edit or stage here: hand back and ask the parent for a "
          "fresh lane with a new worktree (`lane_worktree.sh <name>`) and a short handoff note.")


def kind(d):
    """'linked', 'main' or None (outside a repo, submodule, bare, unreadable) for the checkout holding `d`."""
    d = os.path.abspath(d)
    while not os.path.isdir(d) and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    while True:
        g = os.path.join(d, ".git")
        if os.path.isdir(g):
            return "main"
        if os.path.isfile(g):
            try:
                gd = open(g).read()
            except OSError:
                return None
            return "linked" if "/worktrees/" in gd and "/modules/" not in gd else None
        if os.path.dirname(d) == d:
            return None
        d = os.path.dirname(d)


def bash_targets(cmd, cwd):
    """Directories the git write commands in `cmd` act on (every `&&`/`||`/`;`/`|`/newline segment), [] when none or unparseable."""
    # a heredoc body is data, so with `<<` only the first line is parsed; else each newline is a `;`
    cmd = cmd.split("\n", 1)[0] if "<<" in cmd else cmd.replace("\n", " ; ")
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        toks = list(lex)
    except ValueError:
        return []
    base, out, stack, cur = cwd, [], [], []

    def seg(t):
        nonlocal base
        if len(t) > 1 and t[0] == "cd":
            base = os.path.join(base, t[1])
            return
        if t and t[0] == "env":
            t = t[1:]
        while t and re.match(r"\w+=", t[0]):
            t = t[1:]
        if not t or os.path.basename(t[0]) != "git":
            return
        i, d = 1, base
        while i < len(t) and t[i].startswith("-"):
            if t[i] == "-C" and i + 1 < len(t):
                d = os.path.join(d, t[i + 1])
            i += 2 if t[i] in ("-C", "-c") else 1
        if i < len(t) and t[i] in WRITE and not (t[i] == "stash" and t[i + 1:i + 2] in (["list"], ["show"])):
            out.append(d)

    for t in toks:
        if t and set(t) <= set("&|;()"):
            seg(cur)
            cur = []
            for c in t:
                if c == "(":
                    stack.append(base)  # a subshell's cd must not leak out
                elif c == ")" and stack:
                    base = stack.pop()
        else:
            cur.append(t)
    seg(cur)
    return out


def _state(agent):
    d = os.environ.get("LANE_CWD_GUARD_STATE_DIR") or os.path.join(tempfile.gettempdir(), "claude-lane-cwd")
    return d, os.path.join(d, re.sub(r"[^A-Za-z0-9_-]", "_", agent))


def _trusted(d):
    """True when `d` is a real directory (not a symlink) owned by this user."""
    try:
        st = os.lstat(d)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()


def _has_record(agent):
    d, f = _state(agent)
    try:
        return _trusted(d) and stat.S_ISREG(os.lstat(f).st_mode)
    except OSError:
        return False


def _record(agent):
    d, f = _state(agent)
    os.makedirs(d, mode=0o700, exist_ok=True)
    if not _trusted(d):
        return
    now = time.time()
    for n in os.listdir(d):
        try:
            if now - os.lstat(os.path.join(d, n)).st_mtime > PRUNE_DAYS * 86400:
                os.remove(os.path.join(d, n))
        except OSError:
            pass
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    os.utime(f, follow_symlinks=False)


def check(data):
    """The deny reason for this PreToolUse payload, or None."""
    agent, cwd = data.get("agent_id"), data.get("cwd") or ""
    if not agent or not cwd or os.environ.get("PERUN_LANE_CWD_GUARD") == "off":
        return None
    if kind(cwd) == "linked":
        try:
            _record(agent)
        except OSError:
            pass  # an unwritable state dir must not skip the deny check below
    ti = data.get("tool_input") or {}
    if data.get("tool_name") == "Bash":
        ds = bash_targets(ti.get("command") or "", cwd)
    else:
        fp = ti.get("file_path") or ti.get("notebook_path") or ""
        ds = [os.path.dirname(os.path.join(cwd, fp))] if fp else []
    if ds and _has_record(agent):
        for d in ds:
            if kind(d) == "main":
                return REASON.format(d=d)
    return None


def main():
    try:
        why = check(json.load(sys.stdin))
    except Exception:
        return 0  # fail open
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": why}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
