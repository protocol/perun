# Sourced by scripts that run `git worktree remove`. wt_removable <path>: returns 0 when git can finish the remove, i.e. the
# common git dir's `worktrees/` folder AND the worktree's own admin entry are writable. Otherwise returns 1 and prints the plain
# `git worktree remove <path>` (no --force) to stderr for a human to run outside the sandbox. Never start a remove that can only
# half-complete: git deletes the working files first, then fails on the admin entry, leaving a registered tree with every file gone.
# Fail closed: an unresolvable git dir counts as not removable.

# rail: owner=agentic-delivery, why=never start a worktree remove that a read-only admin dir would leave half-done, review=2027-01-30
wt_removable() {
  local gd
  gd=$(git -C "$1" rev-parse --absolute-git-dir 2>/dev/null) || gd=""
  if [ -n "$gd" ] && test -w "$(dirname "$gd")" && test -w "$gd"; then return 0; fi
  echo "skip $1 (git admin dir not writable here, remove would half-complete). Run outside the sandbox: $(printf 'git worktree remove %q' "$1")" >&2
  return 1
}
