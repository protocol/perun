#!/usr/bin/env bash
# review_checks.sh: REVIEW_SEMGREP_EXTRA runs local semgrep-format rule packs on top of the bundled rules. Only rule files load (no ee, jh,
# doc, hidden or *.test.yml), rows are "ext.<folder>.<rule>", and a pack that fails or holds no rules is a not-checked row. Stub semgrep, no network.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/sgx.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; rm -r -- "$T"' EXIT; fail=0
ok() { echo "ok - $1"; }; bad() { echo "FAIL - $1"; fail=1; }
export PERUN_HEAVY_DIR="$T/heavy" HUB_LOG="$T/hub.log" DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN= TMPDIR="$T/tmp" HOME="$T/home"
unset REVIEW_SEMGREP_EXTRA REVIEW_SEMGREP_CONFIG || true
mkdir -p "$T/repo" "$T/bin" "$T/tmp" "$T/home" "$T/my pack/py" "$T/my pack/ee" "$T/my pack/doc" "$T/my pack/.ci" "$T/broken" "$T/none" && cd "$T/repo"
git init -q . && case "$(git rev-parse --show-toplevel)" in "$(cd "$T" && pwd -P)"/*) ;; *) echo "refusing: repo not under temp dir" >&2; exit 1 ;; esac
G() { git -c user.email=t@example.com -c user.name=t "$@"; }
printf 'x\n' >README.md; G add . && G commit -q -m base && git branch base
printf 'print(1)\n' >a.py; G add . && G commit -q -m code
for f in py/good.yml ee/paid.yml doc/text.yml .ci/hidden.yml py/good.test.yml; do printf 'rules:\n- id: r\n' >"$T/my pack/$f"; done
printf 'stages: [x]\n' >"$T/my pack/py/ci.yml"
printf 'rules:\n- id: r\n' >"$T/broken/broken.yml"
cat >"$T/bin/semgrep" <<'S'
#!/usr/bin/env bash
echo "semgrep $*" >>"$HUB_LOG"
case "$*" in *broken.yml*) exit 7 ;; *good.yml*) printf '{"results":[{"path":"a.py","start":{"line":1},"check_id":"extra-rule","extra":{"message":"m"}}],"errors":[]}' ;; *) printf '{"results":[],"errors":[]}' ;; esac
S
printf '#!/bin/sh\necho %s\n' "'{\"Results\":[]}'" >"$T/bin/trivy"
printf '#!/bin/sh\nexit 0\n' >"$T/bin/gitleaks"; chmod +x "$T/bin/"*
run() { : >"$HUB_LOG"; PATH="$T/bin:$PATH" REVIEW_OFFLINE=1 bash "$RC" --base base --only semgrep 2>"$T/err" >"$T/out"; }
rows() { jq -e "$1" "$T/out" >/dev/null; }
run
! grep -q 'my pack' "$HUB_LOG" && ! rows 'any(.[]; .rule|startswith("ext."))' && ok "unset: no extra call" || bad "unset: $(cat "$HUB_LOG")"
REVIEW_SEMGREP_EXTRA="$T/my pack:$T/broken:$T/none" run
grep -qF -- "--config $T/my pack/py/good.yml" "$HUB_LOG" && ! grep -qE 'paid|text\.yml|hidden|good\.test|ci\.yml' "$HUB_LOG" && ok "only the pack's rule files load" || bad "files: $(cat "$HUB_LOG")"
rows 'any(.[]; .rule=="ext.my_pack.extra-rule" and .file=="a.py" and .tool=="semgrep")' && ok "rows carry ext.<folder>.<rule>" || bad "rows: $(cat "$T/out")"
rows '[.[]|select(.rule=="not-checked")|.message]|any(test("extra rule pack broken did not run")) and any(test("pack none did not run completely \\(no rule files"))' &&
  grep -q 'semgrep extra pack broken' "$T/err" && ok "a failed or empty pack is named, never clean" || bad "gaps: $(cat "$T/out") $(cat "$T/err")"
for d in .hidden doc ee jh; do mkdir -p "$T/$d" && printf 'rules:\n- id: r\n' >"$T/$d/good.yml"; REVIEW_SEMGREP_EXTRA="$T/$d" run
  grep -qF -- "--config $T/$d/good.yml" "$HUB_LOG" && ok "a pack folder named $d is read" || bad "pack $d: $(cat "$T/out")"; done
[ "$fail" = 0 ]
