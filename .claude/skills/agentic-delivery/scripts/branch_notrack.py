#!/usr/bin/env python3
"""Create branch X from start point R in the current repo and finish the switch if a read-only config half-applied it.

Usage: branch_notrack.py X R.  Runs `git switch -c X --no-track R`; if HEAD is not X afterwards but X's tip equals R,
runs `git symbolic-ref HEAD refs/heads/X` only if the index also equals X. Exits 0 only with HEAD on X, nothing staged and a clean status (untracked files ignored); otherwise
prints `half-applied` or the failing check and exits 1. Edge: if X already exists at R and the index equals X (the same state a half-applied switch leaves), the helper cannot tell the two apart and moves HEAD onto X, exit 0; a plain `checkout -b` there fails with `already exists`. If X exists at another tip, or the index differs from X, HEAD is not moved and the exit is 1.
Side effects: moves HEAD in the repo at the current directory; never touches the config file.
"""
import subprocess
import sys


def git(*a):
    p = subprocess.run(["git", *a], capture_output=True, text=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def main(x, r):
    rc, _, err = git("switch", "-c", x, "--no-track", r)
    if rc and err:
        print(err)
    if git("symbolic-ref", "--short", "HEAD")[1] != x:
        tip, start = git("rev-parse", "--verify", f"refs/heads/{x}")[1], git("rev-parse", r)[1]
        # fix up only a switch that created X at R and staged exactly X's tree
        if not (tip and tip == start and git("diff", "--cached", "--quiet", f"refs/heads/{x}")[0] == 0):
            print(f"half-applied: HEAD is not {x}, not moved")
            return 1
        git("symbolic-ref", "HEAD", f"refs/heads/{x}")
        if git("symbolic-ref", "--short", "HEAD")[1] != x:
            print(f"half-applied: HEAD is not {x}")
            return 1
    if git("diff", "--cached", "--quiet")[0] or git("status", "--porcelain", "--untracked-files=no")[1]:
        print("half-applied: index or tree not clean")
        return 1
    print(f"ok: HEAD on {x}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]) if len(sys.argv) == 3 else 2)
