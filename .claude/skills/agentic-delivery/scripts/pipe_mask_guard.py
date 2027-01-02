#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=flag a gate or push piped to tail/head/grep that masks its exit status, review=2027-01-30
"""PreToolUse(Bash) hook: flag a gate/push/merge command piped to tail/head/grep.

`gate | tail` reports the reader's exit status, so a failing gate reads as 0 and a
failed push gets reported as pushed. Reads the hook's stdin JSON (`tool_input.command`).
The command is split on `;`, `&&`, `||` and newlines; each pipeline stage left of a `|`
(or `|&`) is checked. A stage fires when it holds a gate word (git commit/push/merge,
gh pr merge, gh pr/issue create|ready|edit|close|reopen|comment|review|lock, gh label create|edit|delete,
gh api -X/--method PUT|PATCH|DELETE|POST except graphql, pre-commit/pre-push, qa, test(s), lint, gate, ci-gates, pytest, jest,
vitest, build, make, tsc, mypy, ruff, cargo, npm, pnpm, yarn; test/lint/gate also match
inside snake_case names), does not start with a read-only command (grep, cat, ls, git
log/diff/..., after optional if/xargs/timeout/env/VAR= prefixes), and the next stage is
tail|head|grep|tee|sed|awk. Heredoc bodies, comments, quoted strings and `$(...)`/backtick
bodies are handled (a `$(...)` body is checked as its own command list; `sh -c '...'`
bodies are checked recursively, two levels deep). A command with `pipefail`,
`PIPESTATUS` or `pipestatus` anywhere is never flagged.

Default WARN: exit 0 with PreToolUse `hookSpecificOutput.additionalContext` JSON on
stdout. PIPE_MASK_MODE=block: exit 2 with the reason on stderr (the host blocks the
call). Unparseable stdin, a non-Bash tool, or no command -> silent exit 0 (a guard
must never wedge a session). Side effects: none.

Known limits (fix: capture then echo the exit code):
- a gate word only inside a quoted string is not seen, except inside `sh -c '...'`
  bodies (a pipe inside the body, or a reader piped right after it) and double-quoted
  "$..." paths;
- a pipe built across separate commands (cmd > file; tail file) is not a pipe and is
  not checked;
- a gate run under a name with no gate word, and no gate word elsewhere in the command
  (a temp copy, install.sh, land-release.sh), is not seen;
- $(...) with parentheses inside quotes, and nested double quotes inside "$(...)", are
  not parsed;
- heredoc bodies are never read;
- a compound whose closer carries more than a redirect before the pipe, a `case` body with
  pattern labels (`a) cmd`), and a closer on a different line than its pipe are not matched
  to their opener reliably (the body may be missed or over-fire);
- a diff of two files whose names hold a gate word fires (a golden-file diff is a real
  test).
"""
import json
import os
import re
import sys

SEP = re.compile(r";|&&|\|\||\n")
PIPE = re.compile(r"(?<!\|)\|(?!\|)")
HEREDOC = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*\n).*?^\s*\3\s*$", re.S | re.M)
SUBST = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
# one left-to-right scan: a quoted string or a comment is consumed whole, so a quote inside a comment
# or a comment sign inside a quote cannot shift where the next unit starts
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|(?:^|(?<=[\s;&|()]))#[^\n]*", re.M)
SHELL_C = re.compile(r"\b(?:ba|z|da|k)?sh\s+(?:-\w+\s+)*-\w*c\w*\s+('[^']*'|\"(?:\\.|[^\"\\])*\")")
GITOPT = r"git\s+(?:(?:-[Cc]\s+\S+|--\S+)\s+)*"
GITGATE = r"(?:commit|push|merge)(?![\w-])"
# test/lint/gate also match inside snake_case names (test_x.py, comms_lint.py); \b alone treats _ as a letter
# gh state writes; reads (view, list, diff, checks, graphql, GET) stay silent; an implicit POST via -f is out of scope
GHWRITE = (r"gh\s+(?:(?:pr|issue)\s+(?:create|ready|edit|close|reopen|comment|review|lock)|label\s+(?:create|edit|delete)"
           r"|api\b(?!\s+(?:-\S+\s+)*graphql\b)[^|]*?(?:-X|--method)[\s=]*(?i:PUT|PATCH|DELETE|POST))")
WORD = re.compile(r"\b(?:" + GITOPT + GITGATE + r"|gh\s+pr\s+merge|" + GHWRITE + r"|pre-(?:commit|push)|qa|ci-gates|pytest|jest|vitest|build|make|tsc|mypy|ruff|cargo|npm|pnpm|yarn)\b"
                  r"|(?<![A-Za-z0-9])(?:tests?|lint|gate)(?![A-Za-z0-9])")
READER = re.compile(r"&?\s*(?:tail|head|grep|tee|sed|awk)\b")
PREFIX = r"\s*(?:(?:if|elif|while|until|then|do|else|exec|xargs(?:\s+(?:-\S+|\d+))*|timeout\s+\S+|stdbuf(?:\s+-\S+)*|nohup|sudo|time|nice|env|command|[({!]|\$\()\s*|\w+=\S*\s+)*"
READ_ONLY = re.compile(PREFIX + r"(?:grep|egrep|rg|ugrep|cat|ls|find|head|tail|sed|awk|cut|sort|uniq|wc|tr|echo|printf|jq|od|xxd|nl|column|which|pgrep|ps|stat|du|file|basename|dirname|realpath|readlink|shasum|sha256sum|base64|strings|"
                       + GITOPT + r"(?!" + GITGATE + r")[a-z][\w-]*)\b")
VARRUN = re.compile(PREFIX + r"(?:(?:ba|z)?sh|python3?)\s+(?:-\S+\s+)*\"?\$")  # a script run from a $-path
OUTER = re.compile(r"(?:\s*\d*>>?&?\s*[^\s|;&]+)*\s*\|(?!\|)" + READER.pattern)  # pipe right after the -c body
COMPOUND = re.compile(r"(?:(?<=[\s;&|()])|^)(\{|\}|if|fi|for|while|until|select|case|esac|done)(?=[\s;&|()]|$)")
REDIR = re.compile(r"(?:\s+\d*>>?&?\s*[^\s|;&]+)+$")
EXEC = re.compile(r"\s-(?:exec|execdir|ok|okdir)\s+(.*?)(?=@EOX@|\s\+(?:\s|$)|$)")
SAFE = re.compile(r"pipefail|PIPESTATUS|pipestatus")
MSG = (
    "Pipe masks the gate's exit code: `cmd | tail/head/grep` returns the reader's status, so a failure reads as 0. "
    "Capture then echo (`cmd >/tmp/g.log 2>&1; echo exit=$?; tail /tmp/g.log`), or `set -o pipefail`, "
    "or read ${PIPESTATUS[0]} on the next command."
)
GH_MSG = " After a batched gh write, read the state back (`gh pr view \"$n\" --json isDraft`): exit 0 from a reader is not proof it changed."


def _flatten(q):
    t = q.group(0)
    if t[0] == "#":
        return ""
    if t[0] == '"' and "$" in t:  # "$T/scripts/test-x.sh" names what runs: keep the words, drop separators
        return re.sub(r"[|;&\n]", " ", t)
    return "''"


def _texts(cmd):
    s = HEREDOC.sub(r"\1", cmd.replace("\\\n", " ")).replace("\\;", " @EOX@ ")  # find's \; must not split
    s = re.sub(r"\|[ \t]*\n", "| ", s)
    texts, n = [], 1
    while n:  # innermost $(...) / `...` first; each body is checked as its own command list
        s, n = SUBST.subn(lambda m: texts.append(m.group(1) if m.group(1) is not None else m.group(2)) or "SUBST", s)
    return [s] + texts


def _compound(t):
    """Yield (body stage, reader text) for each `} | tail`, `fi | tail`, `done | tail`, `esac | tail`."""
    stack, opener = [], {}
    for m in COMPOUND.finditer(t):
        if m.group(1) in ("}", "fi", "done", "esac"):
            if stack:
                opener[m.end()] = stack.pop()
        else:
            stack.append(m.start())
    for p in PIPE.finditer(t):
        left = REDIR.sub("", t[:p.start()]).rstrip()
        if opener.get(len(left)) is not None and READER.match(t, p.end()):
            for seg in SEP.split(t[opener[len(left)]:len(left)]):
                for st in PIPE.split(seg):
                    yield st, t[p.end():]


def _pairs(texts):
    for text in texts:
        t = QUOTED.sub(_flatten, text)
        for seg in SEP.split(t):
            st = PIPE.split(seg)
            yield from zip(st, st[1:])
        yield from _compound(t)


def _bad(stage):
    """A stage that runs a gate: its own words, or a find -exec body, unless read-only."""
    if re.match(r"\s*(?:for|select|case)\b", stage):
        return False
    return any(WORD.search(c) and not READ_ONLY.match(c) for c in [stage] + EXEC.findall(stage))


def _stages(cmd):
    for text in _texts(cmd):
        for seg in SEP.split(QUOTED.sub(_flatten, text)):
            yield from PIPE.split(seg)


def firing_stage(cmd, depth=0):
    """Return the pipeline stage whose exit code a reader masks, or None."""
    texts = _texts(cmd)
    for g, r in _pairs(texts):
        if _bad(g) and READER.match(r):
            return g
    for text in texts if depth < 2 else ():  # raw text: the -c body is still quoted here
        for m in SHELL_C.finditer(text):
            g = firing_stage(m.group(1)[1:-1], depth + 1)
            if g:
                return g
            # sh -c '<gate>' | tail: the reader masks the whole body's exit code
            if OUTER.match(text, m.end()) and any(_bad(st) for st in _stages(m.group(1)[1:-1])):
                return m.group(0)
    # a renamed copy (bash "$T/t.sh" after sed ... test-x.sh > "$T/t.sh") counts when the command names a gate word
    if any(WORD.search(QUOTED.sub(_flatten, t)) for t in texts):
        for g, r in _pairs(texts):
            if VARRUN.match(g) and READER.match(r):
                return g
    return None


def main():
    try:
        data = json.load(sys.stdin)
        cmd = (data.get("tool_input") or {}).get("command") or ""
    except (ValueError, AttributeError):
        return 0
    g = firing_stage(cmd) if data.get("tool_name", "Bash") == "Bash" else None
    if g is None or SAFE.search(cmd):
        return 0
    msg = MSG + (GH_MSG if re.search(GHWRITE, g) else "")
    try:  # record that the rail fired; this never changes the verdict
        import rail_log
        rail_log.fired("pipe_mask_guard", "stopped" if os.environ.get("PIPE_MASK_MODE") == "block" else "said")
    except Exception:
        pass
    if os.environ.get("PIPE_MASK_MODE") == "block":
        print(msg, file=sys.stderr)
        return 2
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": msg}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
