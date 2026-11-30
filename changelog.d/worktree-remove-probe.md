### Fixed

- Worktree cleanup (`clean_finished.sh`, `_clean_union.sh`, `reclaim_disk.sh`, and the lane reaper in `handback_cap.py`) now checks that git's worktree admin directories are writable before removing a worktree. When they are not, it skips the remove, leaves every file intact and prints the plain `git worktree remove <path>` for a human, instead of deleting the files and then failing (#2544).
