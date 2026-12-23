# bench-payload.sh — caps docs/bench growth (#2531). The auto-update cache clone skips docs/bench (sparse checkout),
# and the raw runs are no longer in the tree (scripts/fetch-bench.sh). Fails when docs/bench at HEAD (git ls-tree, no checkout) exceeds the
# base's file count or bytes by more than 10%, or when SHA256SUMS lists a docs/bench/ path (auto-update's verify_sums
# would then fail on the sparse clone). Planted repos prove each failure; the real repo must pass.
set -euo pipefail
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# base: the tree without the raw runs (tag v1.697.0) and the last unread run log (tag v1.698.0), recomputed with: git ls-tree -r -l HEAD docs/bench
BASE_FILES=5522
BASE_BYTES=47241103

# check REPO FILES BYTES: prints a reason and returns 1 on a breach.
check() {
  local repo=$1 bf=$2 bb=$3 n b ls sums
  # set -e does not apply here (called from `!`/`||`), so every read is checked by hand and fails closed
  ls=$(git -C "$repo" ls-tree -r -l HEAD -- docs/bench) || { echo "git ls-tree failed in $repo: cannot measure docs/bench" >&2; return 1; }
  read -r n b <<< "$(awk '{n++; b+=$4} END {print n+0, b+0}' <<< "$ls")"
  if [ "$n" -eq 0 ]; then
    echo "docs/bench lists 0 files at HEAD: cannot measure (wrong repo or path moved?)" >&2
    return 1
  fi
  if [ $((n * 10)) -gt $((bf * 11)) ] || [ $((b * 10)) -gt $((bb * 11)) ]; then
    echo "docs/bench is $n files / $b bytes, over 110% of the base ($bf files / $bb bytes): keep raw runs out of the tree (#2531), or raise the ceiling in this script in the same PR with a reason" >&2
    return 1
  fi
  if git -C "$repo" cat-file -e HEAD:SHA256SUMS 2>/dev/null; then  # no SHA256SUMS at HEAD: nothing to list
    sums=$(git -C "$repo" show HEAD:SHA256SUMS) || { echo "cannot read SHA256SUMS at HEAD" >&2; return 1; }
    if grep -Eq '(^|[[:space:]]|\*)docs/bench/' <<< "$sums"; then
      echo "SHA256SUMS lists a docs/bench/ path: auto-update's verify_sums would fail on the sparse cache clone" >&2
      return 1
    fi
  fi
}

plant() {  # plant DIR NFILES BYTES_EACH [SUMSLINE]
  local d=$1 i
  git init -q "$d" && mkdir -p "$d/docs/bench/r"
  for ((i = 0; i < $2; i++)); do head -c "$3" /dev/zero > "$d/docs/bench/r/f$i"; done
  printf '%s\n' "${4:-0000  TAGNAME}" > "$d/SHA256SUMS"
  git -C "$d" add -A
  git -C "$d" -c user.name=t -c user.email=t@example.com -c commit.gpgsign=false commit -q -m p
}

T="$(mktemp -d "${TMPDIR:-/tmp}/bench-payload.XXXXXX")"; trap 'rm -rf "${T:?}"' EXIT; export GIT_CEILING_DIRECTORIES="$T"  # the non-repo case must not find a parent repo
plant "$T/ok" 2 5;                          check "$T/ok" 2 10 || { echo "planted ok case failed" >&2; exit 1; }
plant "$T/cnt" 3 1;                         ! check "$T/cnt" 2 100 2>/dev/null || { echo "over-count not caught" >&2; exit 1; }
plant "$T/byt" 2 50;                        ! check "$T/byt" 2 10 2>/dev/null || { echo "over-bytes not caught" >&2; exit 1; }
plant "$T/sum" 2 5 "0000  docs/bench/r/f0"; ! check "$T/sum" 2 10 2>/dev/null || { echo "SHA256SUMS docs/bench not caught" >&2; exit 1; }
plant "$T/big" 2 5 "0000  docs/bench/r/f0"  # SHA256SUMS over 64 KiB, docs/bench on line 1: grep -q must not race git show
for ((i = 0; i < 40000; i++)); do echo "0000000000000000000000000000000000000000000000000000000000000000  .claude/skills/x/f$i"; done >> "$T/big/SHA256SUMS"
git -C "$T/big" add -A && git -C "$T/big" -c user.name=t -c user.email=t@example.com -c commit.gpgsign=false commit -q -m big
! check "$T/big" 2 10 2>/dev/null || { echo "big SHA256SUMS docs/bench not caught" >&2; exit 1; }
mkdir "$T/nogit"; ! check "$T/nogit" 2 10 2>/dev/null || { echo "non-repo not caught" >&2; exit 1; }
check "$ROOT" "$BASE_FILES" "$BASE_BYTES"
echo "bench-payload: ok"
