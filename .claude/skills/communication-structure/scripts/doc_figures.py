#!/usr/bin/env python3
"""Check a doc patch's figures against their source: doc_figures.py --base REF [--head REF] --source FILE [--source FILE ...] [PATH ...].

Diffs `git merge-base REF HEAD` against the working tree (or against --head REF, reading committed text) for `*.md`, or only
the PATHs given; without --head, untracked files count as all-added. Runs from any subdirectory (it works from the repo
root). It runs comms_lint's grounded check on each changed file with one source for the whole run: the --source files plus
the removed lines of every file in the diff, so a figure moved or reworded, even into another file, is not a new claim. Only
hits on added lines count. Code spans, URLs, `#<n>` refs, dotted versions and size-budget-raise markers are blanked first
(identifiers, not stated figures); fenced blocks and lines marked as estimates are skipped by comms_lint. A file whose first
5 lines say it is generated and not to be edited is skipped silently (its generator's gate checks it). Prints
`path:line: figure not in the source: N` per hit, then a summary. Exit 0 clean, 1 hits, 2 cannot read (bad REF, unreadable
--source, git failure). Read-only.
"""
import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import comms_lint  # noqa: E402

BLANK = re.compile(r"`[^`\n]*`|https?://\S+|#\d+\b|\bv?\d+(?:\.\d+){2,}\b|^size-budget-raise:.*")
GENERATED = re.compile(r"\bgenerated\b.*\b(do not|never)\b.*\bedit", re.I)
GIT_BREAKS = re.compile("[\v\f\x1c\x1d\x1e\x85  ]|\r(?!\n)")  # str.splitlines() breaks that git does not


class Unreadable(Exception):
    pass


def git(*args):
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=off", *args], capture_output=True)
    except OSError as e:
        raise Unreadable(f"git: {e.strerror or e}")
    if p.returncode:
        raise Unreadable(f"git {args[0]}: {p.stderr.decode('utf-8', 'replace').strip() or p.returncode}")
    return p.stdout.decode("utf-8", "replace")


def read(path):
    try:
        with open(path, encoding="utf-8", newline="") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Unreadable(f"cannot read {path}: {e}")


def changes(base, head, paths):
    """({path: added line numbers}, removed lines of every file) from a zero-context diff."""
    mb = git("merge-base", base, head or "HEAD").strip()
    spec = paths or ["*.md"]
    out = git("diff", "-U0", "--no-color", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", mb, *([head] if head else []), "--", *spec)
    added, removed, cur, n, hunk = {}, [], None, 0, False
    for ln in out.split("\n"):
        if ln.startswith("diff --git "):
            cur, hunk = None, False
        elif not hunk and ln.startswith("+++ "):
            cur = None if ln.startswith("+++ /dev/null") else ln[6:].split("\t")[0]
            if cur is not None:
                added[cur] = set()
        elif ln.startswith("@@"):
            hunk, n = True, int(re.search(r"\+(\d+)", ln).group(1))
        elif hunk and ln.startswith("+"):
            if cur is not None:
                added[cur].add(n)
            n += 1
        elif hunk and ln.startswith("-"):
            removed.append(ln[1:])
    if not head:
        for path in filter(None, git("ls-files", "-o", "--exclude-standard", "--", *spec).split("\n")):
            added[path] = set(range(1, len(read(path).splitlines()) + 2))
    return added, removed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--head")
    ap.add_argument("--source", action="append", default=[])
    ap.add_argument("paths", nargs="*")
    a = ap.parse_args(argv)
    try:
        srcs = [os.path.abspath(f) for f in a.source]
        paths = [os.path.abspath(p) for p in a.paths]
        os.chdir(git("rev-parse", "--show-toplevel").strip())
        src = [read(f) for f in srcs]
        added, removed = changes(a.base, a.head, paths)
        source = "\n".join(src + removed)
        hits = files = 0
        for path, lines in sorted(added.items()):
            text = git("show", f"{a.head}:{path}") if a.head else read(path)
            if any(GENERATED.search(ln) for ln in text.splitlines()[:5]):
                continue
            text = GIT_BREAKS.sub(" ", text)
            blanked = "\n".join(ln if ln.lstrip().startswith("```") else BLANK.sub(" ", ln) for ln in text.splitlines())
            res = comms_lint.lint("pr", blanked, source=source)
            bad = sorted((h for r in res["rules"] if r["rule"] == "grounded" for h in r["hits"]
                          if h["line"] in lines and h["problem"].startswith("figure not in the source")), key=lambda h: h["line"])
            for h in bad:
                print(f"{path}:{h['line']}: {h['problem']}")
            hits += len(bad)
            files += bool(bad)
    except Unreadable as e:
        print(f"cannot check: {e}")
        return 2
    print(f"doc_figures: {hits} figure(s) not in the source in {files} file(s)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
