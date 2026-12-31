#!/usr/bin/env python3
"""conflict_graph.py - pairwise conflict graph and batches.

  conflict_graph.py BASE [FILE]      (run inside the repo; FILE defaults to stdin)

Input: BASE (any rev) and lines `name sha` (blank lines and `#` comments skipped). Steps:
1. Diff each head three-dot against BASE with --no-renames (a rename lists both paths).
2. For each pair that changes a common file, run `git merge-tree --write-tree --name-only --no-messages`.
   Any non-zero exit is an edge (an error is never a clean pair); the names after the tree line are its files.
   A pair with no common file is never merged: a conflict with no shared path is left to the chain check.
3. Batch 1 = every head outside a greedy vertex cover (highest degree first, ties by name, then drop each pick whose
   partners are all still picked). Repeat on the cover for batch 2, 3, ...
4. Chain-check batch 1 from BASE with merge-tree + commit-tree. Objects only: no ref is written, nothing is pushed.
Output: `edge A B: files`, `batch N: names`, then `chain ok <sha>` or `chain stopped at <name>`.
Exit: 0 chain clean; 1 chain stopped; 2 bad or empty input or a git failure outside merge-tree. Side effects: loose objects only.
"""
import itertools
import os
import subprocess
import sys


def git(*args):
    """Run git; return (exit code, stdout). Identity is pinned so commit-tree works without config."""
    env = dict(os.environ, GIT_AUTHOR_NAME="conflict-graph", GIT_AUTHOR_EMAIL="cg@example.com",
               GIT_COMMITTER_NAME="conflict-graph", GIT_COMMITTER_EMAIL="cg@example.com")
    r = subprocess.run(["git", *args], capture_output=True, text=True, env=env)
    return r.returncode, r.stdout


def changed(base, sha):
    """Set of paths `sha` changes versus the merge base with `base` (three-dot, no rename detection)."""
    rc, out = git("diff", "--no-renames", "--name-only", "-z", f"{base}...{sha}")
    if rc:
        raise SystemExit(f"git diff failed for {sha}")
    return {p for p in out.split("\0") if p}


def edges(base, heads):
    """{(a, b): files} for each conflicting pair that shares a changed file."""
    files = {n: changed(base, s) for n, s in heads.items()}
    found = {}
    for a, b in itertools.combinations(heads, 2):
        if not files[a] & files[b]:
            continue
        rc, out = git("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", heads[a], heads[b])
        if rc:
            found[(a, b)] = sorted({p for p in out.split("\0")[1:] if p})
    return found


def cover(nodes, pairs):
    """Greedy vertex cover of `pairs` over `nodes`, then drop picks whose partners are all still picked."""
    left, picks = set(pairs), []
    while left:
        deg = {}
        for a, b in left:
            deg[a] = deg.get(a, 0) + 1
            deg[b] = deg.get(b, 0) + 1
        n = max(sorted(deg), key=deg.get)
        picks.append(n)
        left = {e for e in left if n not in e}
    keep = set(picks)
    for n in picks:
        partners = {b if a == n else a for a, b in pairs if n in (a, b)}
        if partners <= keep:
            keep.discard(n)
    return keep


def batches(names, pairs):
    """Batches of mutually pairwise-clean names: outside the cover first, then the cover recursively."""
    out, rest = [], list(names)
    while rest:
        pairs = {e for e in pairs if e[0] in rest and e[1] in rest}
        c = cover(rest, pairs)
        out.append([n for n in rest if n not in c])
        rest = [n for n in rest if n in c]
    return out


def chain(base, order, heads):
    """Merge `order` onto `base` as objects. Return (stopped-at name or None, last commit)."""
    rc, cur = git("rev-parse", "--verify", f"{base}^{{commit}}")
    cur = cur.strip()
    for n in order:
        rc, out = git("merge-tree", "--write-tree", cur, heads[n])
        if rc:
            return n, cur
        rc, out = git("commit-tree", out.split("\n")[0], "-p", cur, "-p", heads[n], "-m", f"chain {n}")
        if rc:
            return n, cur
        cur = out.strip()
    return None, cur


def main(argv):
    """CLI entry; returns the exit code."""
    if not 1 <= len(argv) <= 2:
        print(__doc__.split("\n")[2], file=sys.stderr)
        return 2
    heads = {}
    for line in (open(argv[1]) if len(argv) == 2 else sys.stdin):
        if line.strip() and not line.startswith("#"):
            parts = line.split()
            if len(parts) != 2 or parts[0] in heads:
                print(f"bad or duplicate line: {line.strip()!r}", file=sys.stderr)
                return 2
            heads[parts[0]] = parts[1]
    if not heads:
        print("nothing checked: no heads in the input", file=sys.stderr)
        return 2
    try:
        found = edges(argv[0], heads)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    for (a, b), fs in sorted(found.items()):
        print(f"edge {a} {b}: {' '.join(fs)}")
    plan = batches(list(heads), set(found))
    for i, b in enumerate(plan, 1):
        print(f"batch {i}: {' '.join(b)}")
    stopped, cur = chain(argv[0], plan[0], heads) if plan else (None, argv[0])
    print(f"chain stopped at {stopped}" if stopped else f"chain ok {cur}")
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
