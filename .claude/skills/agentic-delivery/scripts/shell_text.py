#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=the hooks that judge a shell command must read its text the way the shell does, review=2027-01-30
"""Reads the usual forms of a shell command as bash and zsh do, for the hooks that judge one. Text in, text out: runs nothing, reads nothing from disk.

A hook that reads a command differently than the shell does lets a command through unseen. `shlex` as Python ships it is such a reader: it
takes the `#` in `a#b` for a comment, and a comment takes the line end with it, so the next line looks like more words of the same command.
Not resolved, so a hook can miss CMD in `echo "$(CMD)"`, `>log CMD`, `function f { CMD; }; f` and `script -q log CMD`, a flag after a redirect, what
stands behind a `$'..'` string or a here-document with an unusual end word (`<<'E OF'`, `<<!`), aliases, and commands put together from variables.
"""
import os
import re

KW = ("{", "}", "if", "then", "else", "elif", "fi", "while", "until", "do", "done", "!", "coproc")
# wrapper -> short flags that take a value (only these consume the next token)
VAL = {"env": "uCSPa", "sudo": "ugCDhprtU", "doas": "uC", "nice": "n", "timeout": "sk", "xargs": "adEILnPsIJSR",
       "stdbuf": "ioe", "ionice": "cnpPu", "time": "fo", "exec": "a", "caffeinate": "tw", "flock": "wEc",
       "command": "", "builtin": "", "watch": "n", "nohup": "", "setsid": "", "chronic": "", "busybox": "", "arch": ""}
LONGVAL = ("--user", "--group", "--chdir", "--host", "--prompt", "--role", "--type", "--other-user", "--unset",
           "--split-string", "--signal", "--kill-after", "--arg-file", "--delimiter", "--max-args",
           "--max-procs", "--max-chars", "--interval")
# a quoted string, an escaped character, a continued line end, `${x%% #*}`, words or a note (`# why`) in backticks, or a comment. `#` starts a comment only where a word starts: not in `a#b`, `$#`, `a\<line end>#b` or zsh's `*(#i)` and `(#i)a*`
PART = re.compile(r"""'[^']*'|"(?:[^"\\]|\\.)*"|\\[^\n](?:\\\n)*#*|(?<=[^\s;&|()<>])(?:\\\n)+#*|\\\n|\$\{[^{}'"`\\\n]*\}|`(?:#[^`\n]*|[^\s;&|)`#'"\\][^`#'"\\\n]*)`|(?<![^\s;&|()<>])#(?!(?<=[^\s;&|()<`${=]\(#)[A-Za-z][^\s'"`]{0,19}\)|(?<=\(#)[A-Za-z][^\s'"`]{0,19}\)[^\s;&|)])[^\n]*""", re.S)
HERE = re.compile(r"""(?<!<)<<(?!<)-?[ \t]*\\?(['"]?)([A-Za-z_][\w.-]*)\1""")


def plain(cmd):
    """`cmd` without its comments and with continued lines joined. Text in quotes stays as it is."""
    return PART.sub(lambda m: "" if re.match("`?#", m[0]) else m[0].replace("\\\n", "") if m[0][0] == "\\" else m[0], cmd)


def nocomment(cmd):
    """`cmd` without its comments: `rm -rf ./build # not /` is judged without the last three words."""
    return PART.sub(lambda m: "" if m[0][0] == "#" else m[0], cmd) if "#" in cmd else cmd


def apart(cmd):
    """`cmd` with a blank between backslash and line end where, outside quotes, that backslash does not continue the line: it ends a comment or is itself escaped."""
    return PART.sub(lambda m: m[0] + " " if m[0] == "\\\\" and cmd[m.end():m.end() + 1] == "\n" or m[0][0] == "#" and m[0][-1] == "\\" else m[0], cmd)


def without_bodies(cmd):
    """`cmd` without the text of its here-documents, from the line after `<<WORD` to the line WORD. Without such an end line everything stays.
    A `<<WORD` in quotes or in a comment counts too."""
    lines, out, n = cmd.split("\n"), [], 0
    alone = [line.strip() for line in lines]
    while n < len(lines):
        first, n = n, n + 1
        while "<<" in lines[first] and n < len(lines) and re.search(r"(?<!\\)(?:\\\\)*\\$", lines[n - 1]):
            n += 1  # `cat <<E \` goes on in the next line, the text comes after that
        out.append("\n".join(lines[first:n]))
        for m in HERE.finditer(out[-1]):
            n = alone.index(m[2], n) + 1 if m[2] in alone[n:] else n
    return "\n".join(out)


def unwrap(seg):
    """(index of the command word, xargs placeholders or None, nested command string or None) for the words of one command: steps over shell
    words (`then`, `{`), `A=1` and prefixes with their options (`timeout -k 5 60`), also under the GNU names of macOS (`gtimeout`)."""
    i, ph, nested = 0, None, None
    while i < len(seg):
        b = os.path.basename(seg[i])
        b = b[1:] if b[:1] == "g" and b[1:] in VAL else b
        if re.match(r"\w+=", seg[i]) or b in KW:
            i += 1
        elif b in VAL:
            vals = VAL[b]
            if b == "xargs":
                ph = ["{}", "%"]
            i += 1
            while i < len(seg) and seg[i].startswith("-"):
                t = seg[i]
                i += 1
                if t == "--":
                    break
                if t.startswith("--"):
                    if b == "xargs" and t.startswith("--replace"):
                        ph.append(t.split("=", 1)[1] if "=" in t else "{}")
                    elif b == "env" and t.startswith("--split-string="):
                        nested = t.split("=", 1)[1]
                    elif "=" not in t and t in LONGVAL:
                        if b == "env" and t == "--split-string" and i < len(seg):
                            nested = seg[i]
                        i += 1
                    continue
                for k, ch in enumerate(t[1:], 1):
                    if b == "xargs" and ch == "i":  # -i[REPL], optional joined value, default {}
                        ph.append(t[k + 1:] or "{}")
                        break
                    if ch in vals:
                        val = t[k + 1:] or (seg[i] if i < len(seg) else "")
                        i += 0 if t[k + 1:] else 1
                        if (b == "env" and ch == "S") or (b == "flock" and ch == "c"):
                            nested = val
                        if b == "xargs" and ch in "IJ":
                            ph.append(val)
                        break
            if b in ("timeout", "flock") and i < len(seg):
                i += 1  # the duration / lock file
                if b == "flock" and seg[i:i + 1] == ["-c"]:
                    nested, i = seg[i + 1] if i + 1 < len(seg) else "", i + 2
        else:
            break
    return i, ph, nested
