#!/usr/bin/env bash
# union-check.sh --base REF [--gates FILE] HEAD... — pre-check the union of waiting heads before the train.
#
# Per-change gates (an affected-test subset against the base) miss a repo-wide scan the subset never selects and a
# failure that needs two waiting changes together. This builds one throwaway DETACHED worktree at REF, cherry-picks
# each head's REF..head commits in the order given (a head that conflicts is aborted, printed `CONFLICT <head>` and
# skipped), runs the battery once, then pins every failing gate by re-running it on REF plus each head alone:
#   <gate> FAIL union-only   fails only with the heads together
#   <gate> FAIL <head>       fails with that head alone (every such head is printed)
#   <gate> FAIL base         already fails on REF
# A union-only failure is then re-run once per applied head on REF plus every other applied head (that head left out;
# one extra tree per head, only when a union-only failure exists). Each head whose left-out tree passes the gate is
# needed by it, printed after the union-only line, one per head in head order:
#   <gate> FAIL <head> with <other needed heads>   (`with another head` when it is the only one needed)
# A left-out tree that cannot be built or replayed prints `union-check: leave-out <head> inconclusive` on stderr.
# Exit 1 when any gate fails or any head conflicts, else 0. Never pushes and never deletes: the tree paths are
# printed for the caller to remove (`git worktree remove --force <path>`). Needs a clean-able git repo as cwd.
#
# --gates FILE replaces the built-in battery: one `name<TAB>command` per line (`#` comments), run with bash in
# the tree with $B set to REF. A gate named `regen` runs first in every tree. SKIP_AFFECTED=1 drops `affected`.
# Fail closed: an unknown head, a duplicate head, or a --gates file that is missing, unreadable, gate-less or has a
# line without `name<TAB>command` exits 2. A pin tree that cannot be built prints `<gate> FAIL unpinned` (rc 1).
# Heads must be linear on REF (a head that merged a newer main replays main's commits). The built-in battery mirrors
# ci.yml's whole-repo gates by hand: re-sync it when ci.yml changes.
set -uo pipefail
base= gates= heads=()
while [ $# -gt 0 ]; do
  case "$1" in
    --base) base="${2:?--base needs a ref}"; shift 2 ;;
    --gates) gates="${2:?--gates needs a file}"; shift 2 ;;
    -*) echo "union-check: unknown option $1" >&2; exit 2 ;;
    *) heads+=("$1"); shift ;;
  esac
done
[ -n "$base" ] && [ "${#heads[@]}" -gt 0 ] || { echo "usage: union-check.sh --base REF [--gates FILE] HEAD..." >&2; exit 2; }
repo="$(git rev-parse --show-toplevel)" || exit 2
B="$(git -C "$repo" rev-parse --verify "$base^{commit}")" || { echo "union-check: unknown base $base" >&2; exit 2; }
for h in "${heads[@]}"; do
  git -C "$repo" rev-parse --verify -q "$h^{commit}" >/dev/null || { echo "union-check: unknown head $h" >&2; exit 2; }
done
[ -z "$(printf '%s\n' "${heads[@]}" | sort | uniq -d)" ] || { echo "union-check: duplicate head" >&2; exit 2; }
if [ -n "$gates" ]; then
  [ -f "$gates" ] && [ -r "$gates" ] || { echo "union-check: cannot read --gates $gates" >&2; exit 2; }
  tab=$'\t'; g="$(grep -vE '^[[:space:]]*(#|$)' "$gates" || true)"
  [ -n "$g" ] || { echo "union-check: no gate in $gates" >&2; exit 2; }
  ! grep -qvE "^[^$tab]+$tab.*[^[:space:]]" <<<"$g" || { echo "union-check: every gate line needs name<TAB>command" >&2; exit 2; }
  gates="$(cd "$(dirname "$gates")" && pwd)/$(basename "$gates")"
fi
T="$(mktemp -d "${TMPDIR:-/tmp}/union-check.XXXXXX")" || exit 2
mkdir -p "$T/logs"
trap 'echo "trees (caller removes; logs in $T/logs): $T"' EXIT
export B TMPDIR="$T"
GIT=(git -c user.name=union-check -c user.email=union-check@example.com -c commit.gpgsign=false)

battery() {  # name<TAB>command lines
  if [ -n "$gates" ]; then grep -vE '^[[:space:]]*(#|$)' "$gates"; return; fi
  cat <<'G'
regen	bash scripts/regen-unlanded.sh "$B"
routing	rr=0; for d in .claude/skills/*/; do bash scripts/ci-gates.sh routing --max-bytes 24000 "$d" || rr=1; done; exit $rr
version	bash scripts/ci-gates.sh version .
privacy	bash scripts/ci-gates.sh privacy --banlist .banlist.txt .
enumeration	bash scripts/ci-gates.sh enumeration .
leaderdoc	bash scripts/check-leader-doc.sh --selftest && bash scripts/check-leader-doc.sh
size	bash scripts/ci-gates.sh size --config scripts/size-budgets.tsv .
benchsize	bash scripts/ci-gates.sh bench-size --config scripts/bench-budget.tsv .
binaries	bash scripts/ci-gates.sh binaries .
mustload	bash scripts/ci-gates.sh mustload --config scripts/mustload-budgets.tsv .
rules	bash scripts/ci-gates.sh rules --baseline scripts/rule-enforcement-baseline.tsv .
sizeratchet	bash scripts/ci-gates.sh size-ratchet --base "$B" --config scripts/size-budgets.tsv .
scorecard	python3 .claude/skills/deep-code-review/scripts/coverage_ledger.py --scorecard .perun/scorecard.json --base "$B"
rulesbase	bash scripts/ci-gates.sh rules --baseline scripts/rule-enforcement-baseline.tsv --base "$B" .
G
  [ -n "${SKIP_AFFECTED:-}" ] || printf 'affected\tbash scripts/run-ci-tests.sh --affected "$B"\n'
}

# run_gate DIR TAG NAME CMD -> rc (log in $T/logs/TAG-NAME.log)
run_gate() { (cd "$1" && bash -c "$4") >"$T/logs/$2-$3.log" 2>&1; }

# mktree TAG -> prints dir of a detached worktree at REF
mktree() { local d="$T/$1"; git -C "$repo" worktree add -q --detach "$d" "$B" >/dev/null 2>&1 || return 1; echo "$d"; }

# pick DIR HEAD -> cherry-pick HEAD's commits; 0 ok, 1 conflict (aborted, tree restored)
pick() {
  local pre c; pre="$(git -C "$1" rev-parse HEAD)"
  for c in $(git -C "$repo" rev-list --reverse --no-merges "$B..$2"); do
    if ! "${GIT[@]}" -C "$1" cherry-pick --allow-empty --keep-redundant-commits "$c" >/dev/null 2>&1; then
      git -C "$1" cherry-pick --abort >/dev/null 2>&1; git -C "$1" reset -q --hard "$pre"; return 1
    fi
  done
}

U="$(mktree union)" || { echo "union-check: cannot create worktree at $B" >&2; exit 2; }
echo "union tree: $U"
ok=() conflict=0
for h in "${heads[@]}"; do
  if pick "$U" "$h"; then ok+=("$h"); else echo "CONFLICT $h"; conflict=1; fi
done
[ "${#ok[@]}" -gt 0 ] || { echo "union-check: no head applied"; exit 1; }

bat="$(battery)"
failed=()
while IFS=$'\t' read -r name cmd; do
  if run_gate "$U" union "$name" "$cmd"; then echo "$name rc=0"; else echo "$name rc=1"; failed+=("$name"); fi
done <<<"$bat"

rc=$conflict
cmd_of() { # awk-v-ok: n is a gate name from the battery
  awk -F'\t' -v n="$1" '$1==n{print substr($0,length(n)+2); exit}' <<<"$bat"; }
if [ "${#failed[@]}" -gt 0 ]; then
  rc=1
  # one tree per base/head; regen first, then only the failing gates
  unpinned=0
  for i in base "${!ok[@]}"; do  # dirs are index-named: head names may collide once sanitized
    d="$(mktree "pin-$i")" || { echo "union-check: pin tree failed for $i" >&2; unpinned=1; continue; }
    [ "$i" = base ] || pick "$d" "${ok[$i]}" || true
    rcmd="$(cmd_of regen)"; [ -z "$rcmd" ] || run_gate "$d" "pin-$i" regen "$rcmd" || echo "$i regen" >>"$T/failhits"
    for g in "${failed[@]}"; do
      [ "$g" = regen ] || run_gate "$d" "pin-$i" "$g" "$(cmd_of "$g")" || echo "$i $g" >>"$T/failhits"
    done
  done
  uo=()
  if [ "$unpinned" = 0 ]; then
    for g in "${failed[@]}"; do [ -n "$(awk -v g="$g" '$2==g' "$T/failhits" 2>/dev/null)" ] || uo+=("$g"); done  # awk-v-ok
  fi
  # ponytail: one tree per applied head, linear in heads; bisect the left-out set when many heads wait
  [ "${#uo[@]}" -eq 0 ] || for i in "${!ok[@]}"; do
    d="$(mktree "out-$i")" || { echo "union-check: leave-out ${ok[$i]} inconclusive" >&2; continue; }
    bad=0; for j in "${!ok[@]}"; do [ "$j" = "$i" ] || pick "$d" "${ok[$j]}" || bad=1; done
    [ "$bad" = 0 ] || { echo "union-check: leave-out ${ok[$i]} inconclusive" >&2; continue; }
    rcmd="$(cmd_of regen)"; rr=0; [ -z "$rcmd" ] || run_gate "$d" "out-$i" regen "$rcmd" || rr=1
    for g in "${uo[@]}"; do
      if [ "$g" = regen ]; then [ "$rr" = 0 ] && echo "$g $i" >>"$T/need"
      else run_gate "$d" "out-$i" "$g" "$(cmd_of "$g")" && echo "$g $i" >>"$T/need"; fi
    done
  done
  for g in "${failed[@]}"; do
    # awk-v-ok: g is a gate name from the battery
    who="$(awk -v g="$g" '$2==g{print $1}' "$T/failhits" 2>/dev/null)"
    if [ "$unpinned" = 1 ]; then echo "$g FAIL unpinned"
    elif [ -z "$who" ]; then
      echo "$g FAIL union-only"
      for i in "${!ok[@]}"; do
        grep -qFx "$g $i" "$T/need" 2>/dev/null || continue
        p=(); for j in "${!ok[@]}"; do [ "$j" = "$i" ] || ! grep -qFx "$g $j" "$T/need" || p+=("${ok[$j]}"); done
        echo "$g FAIL ${ok[$i]} with ${p[*]:-another head}"
      done
    elif grep -qx base <<<"$who"; then echo "$g FAIL base"
    else for w in $who; do echo "$g FAIL ${ok[$w]}"; done; fi
  done
fi
exit "$rc"
