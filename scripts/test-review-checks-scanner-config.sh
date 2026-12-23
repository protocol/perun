#!/usr/bin/env bash
# review_checks.sh scanner configuration: the bundled semgrep rules always run, the repository's own rules run as a second
# call that only adds rows (ids prefixed "repo."), rows on lines that carry a suppression comment are shown, counted and
# (with a reason, on a line the diff did not add) marked Low, and repository ruff-security and zizmor configuration is not loaded.
# Real semgrep, bandit, ruff and zizmor, one at a time on a hermetic PATH; a missing tool prints SKIP for its cases, and
# REQUIRE_SEMGREP=1 makes a missing semgrep fail. Synthetic fixtures, no registry call.
# REVIEW_CHECKS=<path> runs another copy of the script (used to prove the cases fail before the change).
# The live semgrep runner reaches it through scripts/test_review_checks_scanner_config_live.py.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/sccfg.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; find "$T" -depth -delete' EXIT
unset REVIEW_OSV REVIEW_OSV_DB_DIR OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY REVIEW_SEMGREP_CONFIG REVIEW_OFFLINE REVIEW_TRIVY_CACHE REVIEW_FIXTURE_ROWS REVIEW_TEST_CMD ZIZMOR_CONFIG
export DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN= REVIEW_SEMGREP_REGISTRY=0 PERUN_HEAVY_DIR="$T/heavy" REVIEW_LEASE_WAIT=0
n=0 fail=0
t() { local d=$1; shift; n=$((n + 1)); if "$@" >/dev/null 2>&1; then echo "ok - $d"; else echo "FAIL - $d"; fail=$((fail + 1)); fi; }
not() { ! "$@"; }
G() { git -c user.email=t@example.com -c user.name=t "$@"; }
mkdir -p "$T/sys"
for b in bash env git grep sed head tail cat rm mkdir mktemp dirname basename python3 perl timeout gtimeout jq true sort uniq paste tr cut wc awk date cp mv ls find touch tee readlink sleep cmp nice uname tar xargs; do
  p=$(type -P "$b") || continue; ln -s "$p" "$T/sys/$b"
done
tool() { # tool NAME...: true when every NAME is installed; puts exactly those on the PATH used by run
  rm -rf -- "${T:?}/only"; mkdir -p "$T/only"
  local b p
  for b in "$@"; do # a wrapper, not a link: the real tool keeps the host PATH (semgrep calls helpers of its own)
    p=$(type -P "$b") || return 1; printf '#!/bin/sh\nPATH=%q exec %q "$@"\n' "$PATH" "$p" >"$T/only/$b"; chmod +x "$T/only/$b"
  done
}
newrepo() { # newrepo NAME: fresh repo under $T, cwd inside it
  mkdir -p "$T/$1" && cd "$T/$1" && git init -q . && case "$(git rev-parse --show-toplevel)" in "$(cd "$T" && pwd -P)"/*) ;; *) echo "refusing: repo not under temp dir" >&2; exit 1 ;; esac
}
commit() { G add -A && G commit -q --allow-empty -m change; }
base() { commit && git branch -f base; }
run() { PATH="$T/only:$T/sys" bash "$RC" --base base "$@" >"$T/out" 2>"$T/err" || true; }
rows() { jq -e --argjson n "$1" "[.[] | select($2)] | length == \$n" "$T/out"; } # rows COUNT JQ_FILTER
has() { jq -e "any(.[]; $1)" "$T/out"; }
errhas() { grep -qE -- "$1" "$T/err"; }
hidden() { errhas "^review_checks: $1 rows shown although the code asks to hide them\$"; }
nohidden() { not errhas 'asks to hide'; }
low='(.message | test("suppressed-with-reason: low"))'

VULN=$'import subprocess\nfrom flask import request\n\ndef f():\n    subprocess.call(request.args["c"], shell=True)'
CI='.tool=="semgrep" and .rule=="perun.py.command-injection"'
RULE=$'rules:\n- id: local.print\n  pattern: print(...)\n  message: print call\n  languages: [python]\n  severity: INFO'
REPONC='.tool=="semgrep" and .rule=="not-checked" and (.message | test("repository semgrep rules"))'

if tool semgrep; then
  newrepo own; base; printf '%s\n' "$RULE" >.semgrep.yml; printf '%s\nprint("x")\n' "$VULN" >a.py; commit; run
  t "own rule file: the bundled rule still reports" has "$CI"
  t "own rule file: a matching repository rule adds its own row" rows 1 '.tool=="semgrep" and .rule=="repo.local.print"'
  t "own rule file: no not-checked row" rows 0 "$REPONC"

  newrepo broken; base; printf 'rules: [\n' >.semgrep.yml; printf '%s\n' "$VULN" >a.py; commit; run
  t "broken rule file: the bundled rule still reports" has "$CI"
  t "broken rule file: exactly one not-checked row for the repository rules" rows 1 "$REPONC"
  t "broken rule file: semgrep still counts as run" errhas 'analyzers ran:.*semgrep'

  newrepo nosem; base; printf '%s  # nosemgrep\n' "$VULN" >a.py; commit; run
  t "bare nosemgrep: the row is shown" has "$CI"
  t "bare nosemgrep: counted on the closing lines" hidden 1
  t "bare nosemgrep: not marked Low" not has "$CI and $low"

  newrepo above; base; printf '%s\n    # nosemgrep - reviewed with the team\n    subprocess.call(request.args["c"], shell=True)\n' "${VULN%$'\n'*}" >a.py; commit; run
  t "comment on the line above: the row is shown and counted" hidden 1

  newrepo old; printf '%s  # nosemgrep: perun.py.command-injection - reviewed with the team\n' "$VULN" >a.py; base; printf 'x = 1\n' >>a.py; commit; run
  t "reason on a line the diff did not add: Low" has "$CI and $low"
  run --full
  t "reason under --full: Low" has "$CI and $low"

  newrepo new; base; printf '%s  # nosemgrep: perun.py.command-injection - reviewed with the team\n' "$VULN" >a.py; commit; run
  t "reason on a line the diff added: shown, not Low" rows 1 "$CI and ($low | not)"

  newrepo clean; base; printf 'x = 1\n' >a.py; commit; run
  t "clean file: no semgrep row" rows 0 '.tool=="semgrep"'
  t "clean file: no closing count" nohidden

  newrepo opcfg; base; printf '%s\n' "$RULE" >.semgrep.yml; printf 'print("x")\n' >a.py; commit
  printf '%s\n' "${RULE//local./operator.}" >"$T/operator.yml"; REVIEW_SEMGREP_CONFIG="$T/operator.yml" run
  t "operator config: its rules run" has '.tool=="semgrep" and (.rule | test("operator.print$"))'
  t "operator config: repository rules are not added" rows 0 '.tool=="semgrep" and (.rule | startswith("repo."))'
else
  echo "SKIP - semgrep not installed: semgrep cases"
  [ "${REQUIRE_SEMGREP:-}" != 1 ] || { echo "FAIL - REQUIRE_SEMGREP=1 and semgrep is not installed"; fail=$((fail + 1)); }
fi

PY=$'import hashlib\nimport subprocess\n\ndef f(c, d):\n    subprocess.call(c, shell=True)  # nosec\n    return hashlib.md5(d).hexdigest()  # nosec - cache key only, not a credential'
if tool bandit; then
  newrepo bandit; base; printf '%s\n' "$PY" >a.py; commit; run
  t "bandit: a nosec line still gives its row" has '.tool=="bandit" and .rule=="B602"'
  t "bandit: both hidden rows are counted" hidden 2
  t "bandit: a reason on a diff-added line is not Low" rows 0 ".tool==\"bandit\" and $low"

  newrepo banditold; printf '%s\n' "$PY" >a.py; base; printf 'x = 1\n' >>a.py; commit; run
  t "bandit: a reason lowers any rule on an old line" has ".tool==\"bandit\" and .rule==\"B324\" and $low"
  t "bandit: no reason, not Low" rows 0 ".rule==\"B602\" and $low"
  printf 'y = 2\n' >>a.py; printf '# local note\n' >>a.py; run
  t "bandit: a file that differs from HEAD is never lowered" rows 0 "$low"
else
  echo "SKIP - bandit not installed: bandit cases"
fi

if tool ruff; then
  newrepo ruff; base; printf 'import subprocess\n\ndef f(c):\n    subprocess.call(c, shell=True)  # noqa\n' >a.py; commit; run
  t "ruff-security: a noqa line still gives its row" has '.tool=="ruff-security" and .rule=="S602"'
  t "ruff-security: counted" hidden 1

  newrepo rufftoml; base; printf 'import subprocess\n\ndef f(c):\n    subprocess.call(c, shell=True)\n' >a.py
  printf '[lint.per-file-ignores]\n"a.py" = ["S602"]\n' >ruff.toml; commit; run
  t "ruff-security: a ruff.toml that only the head commit has changes nothing" has '.tool=="ruff-security" and .rule=="S602"'
else
  echo "SKIP - ruff not installed: ruff cases"
fi

if tool zizmor; then
  WF=$'on: push\npermissions: {}\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/setup-node@v4'
  newrepo zz; base; mkdir -p .github/workflows; printf '%s\n' "$WF" >.github/workflows/w.yml
  printf 'rules:\n  unpinned-uses:\n    disable: true\n' >.github/zizmor.yml; commit; run
  t "zizmor: a configuration that only the head commit has changes nothing" has '.tool=="zizmor" and .rule=="unpinned-uses"'

  newrepo zzignore; base; mkdir -p .github/workflows; printf '%s # zizmor: ignore[unpinned-uses]\n' "$WF" >.github/workflows/w.yml; commit; run
  t "zizmor: an ignore comment does not remove the row" has '.tool=="zizmor" and .rule=="unpinned-uses"'
  t "zizmor: counted" hidden 1
else
  echo "SKIP - zizmor not installed: zizmor cases"
fi

# A second call that times out adds one row and keeps the bundled result; opengrep gets no unverified flag and says so. Stubs.
stub() { rm -rf -- "${T:?}/only"; mkdir -p "$T/only"; printf '#!/usr/bin/env bash\n%s\n' "$2" >"$T/only/$1"; chmod +x "$T/only/$1"; }
FOUND='{"results":[{"check_id":"perun.py.command-injection","path":"a.py","start":{"line":1},"extra":{"message":"m"}}],"errors":[],"paths":{"scanned":["a.py"]}}'
newrepo slow; base; printf '%s\n' "$RULE" >.semgrep.yml; printf 'x = 1\n' >a.py; commit
stub semgrep "case \"\$*\" in *'--config .semgrep.yml'*) exit 124 ;; esac; printf '%s\\n' '$FOUND'"; run
t "repository rules time out: the bundled row stays" has "$CI"
t "repository rules time out: one not-checked row" rows 1 "$REPONC"
t "repository rules time out: semgrep is not reported as not run" not errhas 'NOT RUN:.*semgrep'
stub opengrep "echo \"\$*\" >>\"$T/og.args\"; printf '%s\\n' '$FOUND'"; run
t "opengrep: says that inline suppressions are honoured" has '.tool=="semgrep" and .rule=="not-checked" and (.message | test("opengrep"))'
t "opengrep: no unverified flag" not grep -q -- '--disable-nosem' "$T/og.args"

printf '%s\n' "$RULE" >"$T/noisy.yml"
stub semgrep "printf '%s\\n' '${FOUND//perun.py.command-injection/javascript.lang.security.audit.unsafe-formatstring.unsafe-formatstring}'"; REVIEW_SEMGREP_CONFIG="$T/noisy.yml" run
t "operator config: a rule the noise filter leaves out is named in a notice" errhas '^review_checks: the noise filter leaves out .*unsafe-formatstring'

echo "$((n - fail)) / $n passed"
[ "$fail" = 0 ]
