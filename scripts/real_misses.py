#!/usr/bin/env python3
"""real_misses.py VERSION BASE: print the "Real misses fixed" block of a release, or nothing.

BASE is the commit of the last release. A row of docs/real-misses.tsv is new when its issue is not in the table
at BASE; with no table at BASE no row is new. All text is built first: on any error (shallow clone, bad row, git
failure) nothing goes to stdout and the exit code is 1. Reads git and two files; writes only stdout; no network.
"""
import json
import subprocess
import sys
from pathlib import Path

TABLE = "docs/real-misses.tsv"


def git(root, *args):
    """Stdout of `git args` in `root`. Raises on a non-zero exit or after 10 s."""
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, timeout=10).stdout


def rows(text):
    """{issue: [what, found_by, needs, test, old_output]} in file order; empty lines and `#` lines
    without a tab are skipped.
    Raises ValueError for a line without six filled tab-separated fields, or an issue used twice."""
    out = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#") and "\t" not in line:
            continue
        f = line.split("\t")
        if len(f) != 6 or not all(x.strip() for x in f):
            raise ValueError(f"not six filled fields: {line!r}")
        if f[0] in out:
            raise ValueError(f"issue {f[0]} used twice")
        out[f[0]] = f[1:]
    return out


def table_at(root, commit):
    """Text of the table at `commit`, or None when that commit has no table. Raises on an unknown commit."""
    return git(root, "show", f"{commit}:{TABLE}") if git(root, "ls-tree", commit, "--", TABLE) else None


def block(root, version, base):
    """The release block for the rows new since `base`, ending in an empty line; "" when there is none."""
    if git(root, "rev-parse", "--is-shallow-repository").strip() != "false":
        raise ValueError("shallow clone: the last release cannot be told apart")
    now = rows((Path(root) / TABLE).read_text(encoding="utf-8"))
    old_text = table_at(root, base)
    new = [] if old_text is None else [i for i in now if i not in rows(old_text)]
    if not new:
        return ""
    repo = json.loads((Path(root) / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["repository"]
    old = git(root, "show", f"{base}:.claude/skills/deep-code-review/VERSION").strip()
    out = f"**Real misses fixed: {len(new)}** (each has a test that fails on v{old} and passes on this version)\n\n"
    for i in new:
        what, found_by, needs, test, _ = now[i]
        out += (f"- {what} Found by `{Path(found_by).name}`, needs {needs}. "
                f"([report]({repo}/issues/{i}), [test]({repo}/blob/v{version}/{test}))\n")
    return out + "\n"


if __name__ == "__main__":
    try:
        version, base = sys.argv[1:]
        text = block(Path(__file__).resolve().parent.parent, version, base)
    except Exception as e:  # any failure means "not checked"; the caller prints that line
        sys.exit(f"real_misses: {e}")
    sys.stdout.write(text)
