#!/usr/bin/env python3
"""file_count.py -- shared helper: how many files a check could have read at or below a path (no CLI, stdlib only)."""
import os


def file_count(path):
    """Files at or below `path`; 1 for a file, 0 for a missing path. `.git` is judged below `path` only, so a checkout stored
    under a `.git/` folder still counts: a `.git` folder is not entered and a `.git` file (linked worktree, submodule) is
    not a file to check. Reads directory entries only; symlinked folders are not followed."""
    if os.path.isfile(path):
        return 1
    n = 0
    for _, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d != ".git"]
        n += sum(f != ".git" for f in files)
    return n
