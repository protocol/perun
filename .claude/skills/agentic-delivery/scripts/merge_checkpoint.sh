#!/usr/bin/env bash
# merge_checkpoint.sh save|status — survive a merge lane that stalls half-done (conflicts resolved but
# unstaged, one denied call) so the next session resumes instead of redoing or aborting.
# save: writes <git-dir>/perun-merge-state (MERGE_HEAD, resolved and unresolved files, next step, state).
#   Needs an in-progress merge; exit 2 otherwise. status: prints a one-line resume instruction, or nothing
#   when no state file exists (exit 0); a stale file (merge no longer in progress) says so, and so does a
#   record whose parents, unmerged index entries or conflicted files have changed. Run in the merge worktree.
set -u
GD=$(git rev-parse --absolute-git-dir) || exit 2
F=$GD/perun-merge-state
top=$(git rev-parse --show-toplevel) && cd "$top" || exit 2  # git lists unmerged paths from the root
# One hash over both parents, the unmerged index entries and what each conflicted file holds now (a link: where it
# points). One cksum reads all files, a missing one gives no line: session_brief.py waits only three seconds for status.
state() {
  { git rev-parse HEAD; cat "$GD/MERGE_HEAD"; git ls-files -u -z
    git diff -z --name-only --diff-filter=U | while IFS= read -r -d '' f; do
      [ -L "$f" ] && printf '%s -> %s\n' "$f" "$(readlink "$f")"
    done
    git diff -z --name-only --diff-filter=U | while IFS= read -r -d '' f; do
      [ ! -L "$f" ] && [ -f "$f" ] && printf '%s\0' "$f"
    done | xargs -0 cksum -- 2>/dev/null
  } | git hash-object --stdin
}
case "${1:-}" in
save)
  [ -f "$GD/MERGE_HEAD" ] || { echo "merge_checkpoint: no merge in progress" >&2; exit 2; }
  un= rs=  # ponytail: a file still listing as unmerged is "resolved" once its conflict markers are gone
  while IFS= read -r -d '' f; do
    if grep -q '^<<<<<<< ' "$f" 2>/dev/null; then un="$un $f"; else rs="$rs $f"; fi
  done < <(git diff -z --name-only --diff-filter=U)
  un=${un# } rs=${rs# }  # ponytail: space-joined, so a path with a space reads ambiguous; classification is per whole path
  if [ -n "$un" ]; then nx="resolve the unresolved files, look at each listed file, then stage it yourself"
  elif [ -n "$rs" ]; then nx="look at each resolved file (git diff -- <file>), stage only those, then git commit --no-edit yourself (let the hooks run; never bypass)"
  else nx="look at what is staged (git diff --cached), then git commit --no-edit yourself (let the hooks run; never bypass)"; fi
  { echo "MERGE_HEAD=$(cat "$GD/MERGE_HEAD")"; echo "resolved=$rs"; echo "unresolved=$un"; echo "next=$nx"; echo "state=$(state)"; } >"$F"
  echo "saved $F" ;;
status)
  [ -f "$F" ] || exit 0
  [ -f "$GD/MERGE_HEAD" ] || { echo "merge checkpoint is stale (no merge in progress); remove $F"; exit 0; }
  v() { sed -n "s/^$1=//p" "$F"; }
  [ "$(v state)" = "$(state)" ] || { echo "merge checkpoint belongs to another state of this merge or of an earlier one; do not follow it: look at git status, then run merge_checkpoint.sh save"; exit 0; }
  echo "resume merge $(v MERGE_HEAD | cut -c1-8): unresolved [$(v unresolved)], resolved [$(v resolved)]; next: $(v next)" ;;
*) echo "usage: merge_checkpoint.sh save|status" >&2; exit 2 ;;
esac
