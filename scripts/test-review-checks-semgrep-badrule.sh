#!/usr/bin/env bash
# review_checks.sh: one broken rule file must not lose the rest of a REVIEW_SEMGREP_EXTRA pack (#2447). Stub semgrep, no network.
# The stub copies semgrep 1.190.0: a schema or YAML error exits 7 with no results; a bad pattern exits 2 and still reports the good rules.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/sgb.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; rm -r -- "$T"' EXIT; fail=0
ok() { echo "ok - $1"; }; bad() { echo "FAIL - $1"; fail=1; }
export PERUN_HEAVY_DIR="$T/heavy" HUB_LOG="$T/hub.log" DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN= TMPDIR="$T/tmp" HOME="$T/home"
unset REVIEW_SEMGREP_EXTRA REVIEW_SEMGREP_CONFIG || true
mkdir -p "$T/repo" "$T/bin" "$T/tmp" "$T/home" "$T/mixed" "$T/pattern" && cd "$T/repo"
git init -q . && case "$(git rev-parse --show-toplevel)" in "$(cd "$T" && pwd -P)"/*) ;; *) echo "refusing: repo not under temp dir" >&2; exit 1 ;; esac
G() { git -c user.email=t@example.com -c user.name=t "$@"; }
printf 'x\n' >README.md; G add . && G commit -q -m base && git branch base
printf 'print(1)\n' >a.py; G add . && G commit -q -m code
for f in a b broken c d; do printf 'rules:\n- id: r\n' >"$T/mixed/$f.yml"; done
printf 'rules:\n- id: r\n' >"$T/pattern/badpattern.yml"
cat >"$T/bin/semgrep" <<'S'
#!/usr/bin/env bash
echo "semgrep $*" >>"$HUB_LOG"
hit() { printf '{"path":"a.py","start":{"line":1},"check_id":"%s","extra":{"message":"m"}}' "$1"; }
case "$*" in
  *broken.yml*) exit 7 ;;
  *badpattern.yml*) printf '{"results":[%s],"errors":[{"level":"error","type":"Rule parse error"}],"paths":{"scanned":["a.py"]}}' "$(hit kept)"; exit 2 ;;
esac
out=
for f in a b c d; do case "$*" in */mixed/$f.yml*) out+="${out:+,}$(hit "from-$f")" ;; esac; done
printf '{"results":[%s],"errors":[]}' "$out"
S
printf '#!/bin/sh\necho %s\n' "'{\"Results\":[]}'" >"$T/bin/trivy"
printf '#!/bin/sh\nexit 0\n' >"$T/bin/gitleaks"; chmod +x "$T/bin/"*
: >"$HUB_LOG"; REVIEW_SEMGREP_EXTRA="$T/mixed:$T/pattern" PATH="$T/bin:$PATH" REVIEW_OFFLINE=1 bash "$RC" --base base --only semgrep 2>"$T/err" >"$T/out"
rows() { jq -e "$1" "$T/out" >/dev/null; }
rows '[.[].rule|select(startswith("ext.mixed."))]|sort == ["ext.mixed.from-a","ext.mixed.from-b","ext.mixed.from-c","ext.mixed.from-d"]' && ok "good rule files still give their findings" || bad "good: $(cat "$T/out")"
rows 'any(.[]; .rule=="not-checked" and (.message|test("pack mixed .*broken\\.yml")))' && ok "the broken file is named" || bad "gap: $(cat "$T/out")"
rows 'any(.[]; .rule=="ext.pattern.kept") and any(.[]; .rule=="not-checked" and (.message|test("badpattern\\.yml")))' && ok "findings beside a bad pattern are kept and the file is named" || bad "pattern: $(cat "$T/out")"
[ "$fail" = 0 ]
