#!/usr/bin/env python3
"""List tracked files that no transcript shows as opened (to-read list subtraction).

Purpose: a lane's report that it read a file is never evidence. This prints
`git ls-files` of --repo minus files that Claude Code JSONL transcripts show opened:
  - a Read tool_use whose matching tool_result is not is_error;
  - a Bash command that is one plain pipeline whose first program is cat, head, tail, nl
    or `sed -n` (no -i, -e, -f) and names the path;
  - a Grep tool_use with output_mode content whose result has `path:LINE:` prefixes on existing files.
A tool_use with no matching tool_result, or an is_error one, never counts. When unsure,
nothing is credited: a false "unread" costs one re-read, a false "read" defeats the check.

Usage:
  read_coverage.py --repo DIR --transcript FILE [--transcript FILE ...]
                   [--also-root DIR ...] [--exclude TSV]
  --also-root maps absolute paths under another checkout onto the same relative path in --repo.
  --exclude is a TSV of `path<TAB>reason`; an empty reason is an error; a path that is not
  tracked draws a warning on stderr.

Output: unread paths, one per line, then `unread N of M tracked, excluded K`
(K = excluded paths that were also unread).

Edge cases: relative paths resolve against the `cwd` of the JSONL line that made
the call (Grep: against its `path`); tool_result content may be a string or a list of text
blocks; a Bash command containing ; & || newline backtick $( < > or a cd word is skipped whole,
so only the first pipeline segment is read; blocks with no id are ignored; a non-dict input
counts as empty; each path maps as realpath(dirname) plus basename, so a tracked symlink is
credited as itself; gitlinks (submodules) are not listed; paths outside --repo and every
--also-root are ignored. Opened counts, not fully read: a partial Read or `head -1` credits the file.

Side effects: none (reads only; runs `git ls-files`).
Exit codes: 1 if N>0, 0 if none unread, 2 on unreadable/bad input or nothing tracked.
"""
import argparse, json, os, re, shlex, subprocess, sys

READERS = {"cat", "head", "tail", "nl", "sed"}
# options whose next argument is a value, not a path
VALUE_OPTS = {"head": {"-n", "-c", "--lines", "--bytes"}, "tail": {"-n", "-c", "--lines", "--bytes"},
              "nl": {"-b", "-d", "-f", "-h", "-i", "-l", "-n", "-s", "-v", "-w"}, "cat": set(), "sed": set()}
UNSAFE = re.compile(r"[;&<>`\n]|\|\||\$\(")


def die(msg):
    print(f"read_coverage: {msg}", file=sys.stderr)
    sys.exit(2)


def text_of(c):
    if isinstance(c, str):
        return c
    if not isinstance(c, list):
        return ""
    return "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and isinstance(b.get("text", ""), str))


def bash_paths(cmd):
    if not isinstance(cmd, str) or UNSAFE.search(cmd):
        return
    try:
        w = shlex.split(cmd.split("|", 1)[0])
    except ValueError:
        return
    if not w or "cd" in w or w[0] not in READERS:
        return
    prog, args = w[0], w[1:]
    if prog == "sed":
        # needs -n; -i writes; -e/-f put the script elsewhere
        if "-n" not in args or any(a.startswith(("-e", "-f", "--e", "--f", "--in")) or re.match(r"-[a-zA-Z]*[ief]", a) for a in args):
            return
        script = next((i for i, a in enumerate(args) if not a.startswith("-")), None)
        if script is not None:
            args = args[:script] + args[script + 1:]
    skip = False
    for a in args:
        if skip:
            skip = False
        elif a in VALUE_OPTS[prog]:
            skip = True
        elif not a.startswith("-"):
            yield a


def opened(path):
    """Yield (raw_path, cwd) for each verified open in one transcript."""
    uses, results = {}, {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for n, raw in enumerate(f, 1):
                if not raw.strip():
                    continue
                try:
                    rec = json.loads(raw)
                except ValueError:
                    die(f"{path}:{n}: bad JSON")
                msg = rec.get("message") if isinstance(rec, dict) else None
                blocks = msg.get("content") if isinstance(msg, dict) else None
                if not isinstance(blocks, list):
                    continue
                cwd = rec.get("cwd") if isinstance(rec.get("cwd"), str) else ""
                for b in blocks:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use" and b.get("id"):
                        inp = b.get("input")
                        uses[b["id"]] = (b.get("name"), inp if isinstance(inp, dict) else {}, cwd)
                    elif b.get("type") == "tool_result" and b.get("tool_use_id"):
                        results[b["tool_use_id"]] = b
    except OSError as e:
        die(f"{path}: {e}")
    for i, (name, inp, cwd) in uses.items():
        r = results.get(i)
        if r is None or r.get("is_error"):
            continue
        # ponytail: "opened" is the ceiling; a partial Read (offset/limit) or head -1 still credits the file
        if name == "Read" and isinstance(inp.get("file_path"), str) and inp["file_path"]:
            yield inp["file_path"], cwd
        elif name == "Bash":
            for p in bash_paths(inp.get("command")):
                yield p, cwd
        elif name == "Grep" and inp.get("output_mode") == "content":
            base = os.path.join(cwd, inp["path"]) if isinstance(inp.get("path"), str) else cwd
            if os.path.isfile(base):
                continue  # single-file search prints no path prefix
            for ln in text_of(r.get("content", "")).splitlines():
                m = re.match(r"(.+?):\d+:", ln)
                if m and os.path.isfile(os.path.join(base, m.group(1))):
                    yield m.group(1), base


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--transcript", action="append", default=[])
    ap.add_argument("--also-root", action="append", default=[])
    ap.add_argument("--exclude")
    a = ap.parse_args()
    if not a.transcript:
        die("need at least one --transcript")
    repo = os.path.realpath(a.repo)
    g = subprocess.run(["git", "-C", repo, "ls-files", "-z", "-s"], capture_output=True)
    if g.returncode:
        die(f"git ls-files failed: {g.stderr.decode('utf-8', 'replace').strip()}")
    tracked = []
    for e in g.stdout.decode("utf-8", "replace").split("\0"):
        meta, _, p = e.partition("\t")
        if p and not meta.startswith("160000"):
            tracked.append(p)
    if not tracked:
        die(f"{repo}: no tracked files")
    excl = {}
    if a.exclude:
        try:
            with open(a.exclude, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError as e:
            die(f"{a.exclude}: {e}")
        for n, ln in enumerate(lines, 1):
            if not ln.strip() or ln.startswith("#"):
                continue
            p, _, why = ln.partition("\t")
            if not p.strip() or not why.strip():
                die(f"{a.exclude}:{n}: exclusion needs path<TAB>reason")
            p = os.path.normpath(p.strip())
            if p not in tracked:
                print(f"read_coverage: warning: excluded path not tracked: {p}", file=sys.stderr)
            excl[p] = why.strip()
    roots = [repo] + [os.path.realpath(r) for r in a.also_root]
    seen = set()
    for t in a.transcript:
        for raw, cwd in opened(t):
            j = os.path.join(cwd, raw)
            base = os.path.basename(j)
            if not base:
                continue
            p = os.path.join(os.path.realpath(os.path.dirname(j)), base)
            for r in roots:
                if p.startswith(r + os.sep):
                    seen.add(os.path.relpath(p, r))
                    break
    unread = [p for p in tracked if p not in seen]
    shown = [p for p in unread if p not in excl]
    print("\n".join(shown + [f"unread {len(shown)} of {len(tracked)} tracked, excluded {len(unread) - len(shown)}"]))
    sys.exit(1 if shown else 0)


if __name__ == "__main__":
    main()
