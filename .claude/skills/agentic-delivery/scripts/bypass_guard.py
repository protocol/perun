#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=deny a git hook bypass: fix the failing hook instead, review=2027-01-30
"""PreToolUse(Bash) hook: deny a git hook bypass. Fix the failing hook; never bypass it.

Denies (exit 2, reason on stderr; the host blocks the call) a command that runs
`git commit|push|merge` with `--no-verify` (or an unambiguous prefix such as `--no-verif`), `git commit -n`
(also bundled, e.g. `-an`), with an env prefix `HUSKY=0` / `HUSKY_SKIP_HOOKS=` / `SKIP=` /
`GIT_CONFIG_COUNT|KEY_n|PARAMETERS=`, or any git call with `-c core.hooksPath=` /
`--config-env=core.hooksPath=`; also `git config core.hooksPath` (write form).

Parsing: comments out and continued lines joined (`shell_text.py`, which also names the forms it misses), then shlex tokens, split into segments on
newline, `;`, `&&`, `||`, `|`. Per segment shell words (`then`, `do`, `{`) and prefixes (`env -i A=1`, `timeout 60`, `xargs -n 1`) are stepped over, their
VAR=val tokens are env, the next token is argv0; git means basename(argv0) == "git" (so /usr/bin/git matches), `bash|sh|zsh -c STR` (also `-lc`),
`env -S STR` and `eval STR` recurse. A bare or `export VAR=val` segment is sticky env for the rest of the command. Option values (the `-m`/`-F`
argument) are skipped, so a message that says `--no-verify` or `SKIP=1` is not a hit. A command with a here-document is also read without its
text, because one apostrophe there ("Don't") breaks the reading at that point.

Also denies a command that names `approvals` when its text also says `perun` (the lane folder `perun-wt/` apart) or the session stands below a `.perun` folder. It passes when
the line parses, every segment is a read-only command (cat/ls/grep/head/tail/wc/stat/test/diff) and the text holds no `>`, backtick or `$(`.
Any other `approvals` (`src/approvals`) counts as the project's own; two switches of other tools (SWITCH) do not. Only a verified human writes gate-override approvals (an owner-run
`!` command, which bypasses this hook); a lane never self-approves. This is a TRIPWIRE for honest mistakes; the boundary is the sandbox / filesystem permissions on `.perun/approvals`.

Unparseable input (a quote that never closes) -> the words before it are judged, the rest is allowed plus a one-line stderr note (none when only the text of a here-document broke it).
# ponytail: a deny hook that blocks on a parse error breaks legit commands, so it fails open; ceiling:
# guards honest mistakes; deliberate evasion is backstopped by the host classifier. `g=git; $g commit -n`, aliases and scripts that wrap git are not seen. Upgrade: resolve the command
# through the shell, or a git-level hook (core.hooksPath is the thing being protected, so none here).
Side effects: none.
"""
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if __name__ == "__main__":  # a guard that fails has checked nothing, and any exit code but 2 lets the command run
    sys.excepthook = lambda t, e, _: (print(f"Blocked: bypass_guard.py failed ({t.__name__}: {e}), so the command was not checked. It needs shell_text.py beside it: if this comes again, re-run Perun's install.sh in a terminal.", file=sys.stderr, flush=True), os._exit(2))
from shell_text import plain, unwrap, without_bodies

GATED = ("commit", "push", "merge")
ARG_SHORT = {"commit": "mFCctuz", "merge": "mFsX", "push": "o"}  # short flags whose value is the next token
ARG_LONG = {"message", "file", "author", "date", "cleanup", "template", "reuse-message", "reedit-message",
            "fixup", "squash", "strategy", "strategy-option", "repo", "receive-pack", "exec", "push-option"}
GIT_OPT_VAL = ("-c", "-C", "--git-dir", "--work-tree", "--namespace", "--exec-path")
MSG = ("Blocked git hook bypass ({why}). Fix the failing hook; never bypass it "
       "(no --no-verify, commit -n, HUSKY=0, SKIP=, GIT_CONFIG_*, core.hooksPath).")


APPROVALS = "approvals"
SWITCH = re.compile(r"bypass-approvals|\.claude/approvals")  # Codex without approvals and sandbox; the policy file `.claude/approvals.yml`
READ = ("cat", "ls", "grep", "head", "tail", "wc", "stat", "test", "[", "diff")
HUMAN = "a gate override (.perun/approvals) needs a verified human, never a lane"
HUMAN_MSG = ('Blocked: line {} of this command names "approvals" ({}). .perun/approvals holds gate overrides: '
             'only a verified human writes there, never a lane. Nor does a lane switch off another tool\'s approvals. If the word stands only in a comment or a text there, leave it out. '
             'The project\'s own approvals pass when the command does not say "perun".')


def _ours(cmd, cwd=""):
    """True when the `approvals` that `cmd` names can be `.perun/approvals`: the text says `perun` too, or the session stands below a `.perun` folder. A SWITCH counts too."""
    low = cmd.lower().replace("perun-wt/", "")  # the folder of Perun's own lanes (lane_worktree.sh) says nothing about `.perun`
    return APPROVALS in low and (bool(SWITCH.search(low) or re.search(r"perun(?![a-z])", low)) or ".perun" in re.split(r"[\\/]", cwd.lower()))  # not `pricePerUnit`


def _approval_write(cmd, segs, cwd=""):
    """Fail closed: a command that can mean `.perun/approvals` is denied unless every segment is led by a read-only
    command and the text holds no `>`, backtick or `$(` (targets are not read, so no exceptions)."""
    read = cmd + "\n" + " ".join(t for g in segs for t in g)  # also as the shell reads it, without quotes
    return _ours(read, cwd) and (bool(re.search(r">|`|\$\(", cmd))
                                 or not all(os.path.basename(g[0]) in READ for g in segs if g))


def _where(cmd):
    """(line number, word) of the `approvals` in `cmd` that can be `.perun/approvals`, else of the first; `?` and the bare name when only the parsed command holds it (a name joined from parts)."""
    hits = [(n, w) for n, line in enumerate(cmd.split("\n"), 1) for w in re.findall(r"(?<!\S)\S*approvals\S*", line, re.I)]
    n, w = next((h for h in hits if _ours(h[1])), hits[0] if hits else ("?", APPROVALS))
    return n, w[:60]


def _env_bad(a):
    k, _, v = a.partition("=")
    return (k == "HUSKY" and v == "0") or k in ("HUSKY_SKIP_HOOKS", "SKIP", "GIT_CONFIG_COUNT",
                                                 "GIT_CONFIG_PARAMETERS") or k.startswith("GIT_CONFIG_KEY_")


def _git(args):
    """Reason `git <args>` bypasses hooks, or ''. Also returns the gated subcommand via the 2nd value."""
    i, sub = 0, ""
    while i < len(args):
        t = args[i]
        if t in GIT_OPT_VAL:
            if t == "-c" and i + 1 < len(args) and args[i + 1].lower().startswith("core.hookspath"):
                return "-c core.hooksPath=", ""
            if t == "--config-env" and i + 1 < len(args) and args[i + 1].lower().startswith("core.hookspath"):
                return "--config-env core.hooksPath", ""
            i += 2
        elif t.lower().startswith("--config-env=core.hookspath"):
            return "--config-env core.hooksPath", ""
        elif t == "--config-env":
            i += 2
        elif t.startswith("-"):
            i += 1
        else:
            sub = t
            break
    rest = args[i + 1:]
    if sub == "config" and any("core.hookspath" in t.lower() for t in rest) \
            and not {"--get", "--get-all", "--list", "-l", "--unset", "--unset-all"} & set(rest):
        return "git config core.hooksPath", ""
    if sub not in GATED:
        return "", ""
    j = 0
    while j < len(rest):
        t = rest[j]
        j += 1
        if t == "--":
            break
        if t.startswith("--"):
            name = t[2:].split("=")[0]
            if len(name) >= 4 and "no-verify".startswith(name):
                return "--no-verify", sub
            if name in ARG_LONG and "=" not in t:
                j += 1
        elif re.fullmatch(r"-[A-Za-z]+", t):
            for k, ch in enumerate(t[1:], 2):
                if ch == "n" and sub == "commit":
                    return "commit -n", sub
                if ch in ARG_SHORT[sub]:
                    j += k == len(t)  # value is the next token only when the flag ends the bundle
                    break
                if ch == "S":
                    break
    return "", sub


# A command `git config core.hooksPath` with nothing after it only shows the setting; xargs and eval could add a value, so a text with them is judged as it stands
READS = re.compile(r"((?:^|(?<!\\)[;|&(\n])[ \t]*git(?: -C [\w./~-]+)? config(?: --(?:global|local|system|worktree))?)(?: get)? core\.hooksPath(?=\s*(?:2>(?:/dev/null|&1)\s*)?(?:$|[;|\n)]|&&))", re.I)


def bypass(cmd, _sticky=None, cwd="", _short=False):
    """Return the reason `cmd` bypasses git hooks, or '' when it does not (what follows a parse error is allowed). `cwd` is the session's folder."""
    sticky = _sticky if _sticky is not None else []
    short = without_bodies(cmd) if "<<" in cmd and not _short else cmd
    if short != cmd:
        r = bypass(short, _sticky, cwd, True)  # True: take nothing more out, or each further line `E` behind a `<<E` costs a call
        if r:
            return r
    text = plain(cmd)
    text = text if _sticky is not None or re.search("xargs|eval", cmd) else READS.sub(r"\1 --get core.hooksPath", text)
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
    toks = []
    try:
        for t in lex:
            toks.append(t)
    except ValueError as e:  # the shell runs what stands before the break, so that part is judged
        if _ours(cmd, cwd):
            return HUMAN
        if short == cmd:  # else it was read without the here-document
            print(f"bypass_guard: could not parse the end of the command ({e}); that part is allowed", file=sys.stderr)
    segs = [[]]
    for t in toks:
        if re.fullmatch(r"[;&|()<>\n]+", t):
            segs.append([])
        else:
            segs[-1].append(t)
    if _approval_write(cmd, segs, cwd):
        return HUMAN
    gated = False
    for seg in segs:
        i, _, nested = unwrap(seg)
        env = [t for t in (seg if seg[i:i + 1] == ["export"] else seg[:i]) if "=" in t and _env_bad(t)]
        bad = env[0] if env else ""
        if i >= len(seg) or seg[i] == "export":  # bare assignment / export: sticky for the rest of the command
            sticky += env
        name = os.path.basename(seg[i]) if i < len(seg) else ""
        if name == "eval":
            nested = " ".join(seg[i + 1:])
        elif name in ("bash", "sh", "zsh", "dash"):
            k = next((k for k in range(i + 1, len(seg)) if re.fullmatch(r"-(?!rcfile)[A-Za-z]*c[A-Za-z]*", seg[k])), len(seg))
            nested = next((t for t in seg[k + 1:] if t[:1] != "-"), nested)
        if nested:
            inner = sticky + env
            r = bypass(nested, inner, cwd)
            if r:
                return r
            sticky += inner[len(sticky + env):]  # what `eval 'export SKIP=1'` sets holds after it too
        if name == "git":
            r, sub = _git(seg[i + 1:])
            if r:
                return r
            if sub:
                gated = True
                if bad:
                    return f"env {bad}"
    if gated and sticky:
        return f"env {sticky[0]}"
    # a continued line can hold the command of a launcher unknown here (`op run -- \`), so each line is judged by itself too
    return bypass(re.sub(r"\\+\n", "\n", cmd), None, cwd) if _sticky is None and "\\\n" in cmd else ""


def main():
    try:
        data = json.load(sys.stdin)
        cmd = (data.get("tool_input") or {}).get("command") or ""
        cwd = str(data.get("cwd") or "")
    except (ValueError, AttributeError):
        return 0
    why = bypass(cmd, cwd=cwd) if data.get("tool_name", "Bash") == "Bash" else ""
    if why:
        print(HUMAN_MSG.format(*_where(cmd)) if why == HUMAN else MSG.format(why=why), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    rc = main()
    if rc == 2:
        try:  # record that the rail fired; this never changes the verdict
            import rail_log
            rail_log.fired("bypass_guard")
        except Exception:
            pass
    sys.exit(rc)
