#!/usr/bin/env bash
# Regression: a hub run and a test run leave nothing behind in TMPDIR, and an interrupted hub run ends with what it has. A stub kics makes a temporary folder and never removes it
# (as KICS does when its time limit ends it); a stub CI test does the same under run-ci-tests.sh. Then the stub signals the hub
# while it runs (as `timeout 100 review_checks.sh` would): the run stops the scanner, prints the finished rows and the cut line, and
# exits non-zero. Offline, pruned PATH.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-tmpleft.XXXXXX") && [ -n "$T" ] || exit 1; trap 'rm -rf "$T"' EXIT
fail=0
ok() { printf 'ok   %s\n' "$1"; }
bad() { printf 'FAIL %s\n' "$1"; fail=1; }

mkdir "$T/bin" "$T/repo" "$T/hub" "$T/run"
export HOME="$T" PERUN_HEAVY_DIR="$T/heavy" REVIEW_LEASE_WAIT=0 # never wait for this machine's heavy lease
for c in git python3 perl bash sh env sed grep awk head tail cut sort uniq tr wc cat cp rm mkdir mktemp dirname basename realpath sleep date timeout; do
  p=$(command -v "$c") && ln -s "$p" "$T/bin/$c" || true
done
cat >"$T/bin/kics" <<'SH'
#!/bin/sh
mktemp -d "${TMPDIR:-/tmp}/kics-extract-XXXXXX" >>"$STUB_LOG"
while [ $# -gt 0 ]; do [ "$1" != -o ] || echo '{"queries": null}' >"$2/results.json"; shift; done
SH
chmod +x "$T/bin/kics"

cd "$T/repo"
git init -q . && printf 'FROM scratch\n' >Dockerfile && git add . && git -c user.email=t@example.com -c user.name=t commit -qm base
STUB_LOG="$T/stub.log" PATH="$T/bin" TMPDIR="$T/hub" bash "$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh" --full >"$T/out" 2>&1 || true
if [ -s "$T/stub.log" ]; then ok "the hub ran the stub scanner"; else bad "the stub scanner never ran"; tail -5 "$T/out"; fi
left=$(ls -A "$T/hub"); [ -z "$left" ] && ok "the hub left nothing in TMPDIR" || bad "the hub left in TMPDIR: $left"

# Interrupted runs. A stub signals the hub's process group, as Ctrl-C does, at the moment that $AT names: a scanner while it runs, python3 while the hub reads
# the result of gitleaks (read) or prints the closing report (report). The stub git notes each call that holds a copy of the hub's output.
printf 'if then\n' >broken.sh; printf '{}\n' >package-lock.json; printf 'module x\n\ngo 1.22\n' >go.mod
printf 'package x\n\nimport "testing"\n\nfunc FuzzX(f *testing.F) { f.Fuzz(func(t *testing.T, b []byte) {}) }\n' >x_test.go
git add . && git -c user.email=t@example.com -c user.name=t commit -qm broken
REAL_GIT=$(command -v git) REAL_PY=$(command -v python3) REAL_DATE=$(command -v date) REAL_SED=$(command -v sed) REAL_MKTEMP=$(command -v "mktemp") REAL_CHMOD=$(command -v chmod); export REAL_MKTEMP REAL_CHMOD REAL_GIT REAL_PY REAL_DATE REAL_SED FD_LOG="$T/fd.log" REVIEW_OFFLINE=1 REVIEW_TEST_CMD="python3 $T/ctrl_c.py"
rm -f "$T/bin/git" "$T/bin/python3" "$T/bin/date" "$T/bin/sed" "$T/bin/kics"
# the project's own test: a program that it starts ends on Ctrl-C (a background command of a script ignores it)
cat >"$T/ctrl_c.py" <<'PY'
import signal, subprocess, sys
p = subprocess.Popen([sys.executable, "-c", "import time; print('up', flush=True); time.sleep(9)"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
p.stdout.readline(); p.send_signal(signal.SIGINT)
try: p.wait(5)
except subprocess.TimeoutExpired: p.kill(); sys.exit("the program ignores SIGINT")
PY
cat >"$T/bin/kics" <<'SH'
#!/bin/sh
t=${0##*/}
[ "$t $1" != "go env" ] || echo go1.22.0
[ "$AT" = "$t" ] || exit 0
case "$t $1" in "go -C") ;; "go "*) exit 0 ;; *) mktemp -d "${TMPDIR:-/tmp}/$t-XXXXXX" >/dev/null ;; esac
echo $$ >"$STUB_PID"
[ "$STUB_SIG" != TERM ] || trap '' TERM
kill -"$STUB_SIG" -"$(cat "$HUB_PGID")"
exec sleep 30
SH
cat >"$T/bin/gitleaks" <<'SH'
#!/bin/sh
while [ $# -gt 0 ]; do [ "$1" != -r ] || echo '[]' >"$2"; shift; done
SH
cat >"$T/bin/python3" <<'SH'
#!/bin/sh
case "$AT" in
  read) tail -n 1 "$TMPDIR"/review.*/progress 2>/dev/null | grep -q '^done gitleaks ' ;;
  report) [ -n "${REVIEW_STATE:-}" ] ;;
  *) false ;;
esac && { trap '' "${STUB_SIG:-TERM}"; kill -"${STUB_SIG:-TERM}" -"$(cat "$HUB_PGID")"; }
[ -z "${RANK_LOG:-}" ] || [ -z "${REVIEW_STATE:-}" ] || echo "${REVIEW_EXPLOIT_RANK:-unset}" >>"$RANK_LOG" # what the closing report sees
exec "$REAL_PY" "$@"
SH
# date, as the hub stamps the start of the scanner after gitleaks (TMPDIR is the run folder there)
cat >"$T/bin/date" <<'SH'
#!/bin/sh
[ "$AT" != start ] || ! tail -n 1 "$TMPDIR/progress" 2>/dev/null | grep -q '^done gitleaks ' || { trap '' TERM; kill -TERM -"$(cat "$HUB_PGID")"; }
exec "$REAL_DATE" "$@"
SH
# sed, slow while the hub waits for the result of ownership in `while IFS=<tab> read`: that IFS must not reach the cut line
cat >"$T/bin/sed" <<'SH'
#!/bin/sh
case "$AT $*" in "fields "*': OWNERSHIP: '*) trap '' TERM; kill -TERM -"$(cat "$HUB_PGID")"; sleep 1 ;; esac
exec "$REAL_SED" "$@"
SH
cat >"$T/bin/git" <<'PL'
#!/usr/bin/env perl
# looks at every descriptor from 3 up: bash itself can move a copy to 10 or above
use POSIX (); my @o = stat $ENV{HUB_OUT};
for my $fd (3 .. 99) { my @s = POSIX::fstat($fd) or next; next if "@s[0, 1]" ne "@o[0, 1]"; open my $l, ">>", $ENV{FD_LOG}; print $l "$fd: @ARGV\n"; last }
exec $ENV{REAL_GIT}, @ARGV or exit 127;
PL
chmod +x "$T/bin/kics" "$T/bin/gitleaks" "$T/bin/python3" "$T/bin/date" "$T/bin/sed" "$T/bin/git"; ln -s kics "$T/bin/syft"; ln -s kics "$T/bin/go"
mkdir "$T/keepdir"; : >"$T/keep"; : >"$T/keepdir/f" # not made by the hub; passed under names that its cleanup uses
cut_run() { # cut_run AT SIG WANTED_EXIT [SCANNER named in the cut line; none: no cut line]
  local at=$1 sig=$2 want=$3 named=${4:-} n="$1 SIG$2" f="$T/$1-$2" start=$SECONDS rc=0 took left
  mkdir "$f"
  ks="$T/keep" td="$T/keepdir" AT=$at STUB_SIG=$sig STUB_PID="$f.pid" HUB_PGID="$f.pgid" HUB_OUT="$f.out" PATH="$T/bin" TMPDIR="$f" DCR_USER_BIN='' \
    perl -e '$f=shift; $p=fork; unless($p){$SIG{INT}="DEFAULT"; setpgrp 0,0; open F,">",$f; print F $$; close F; exec @ARGV} waitpid $p,0; exit($?&127?128+($?&127):$?>>8)' \
    "$f.pgid" bash "$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh" --full --fuzz --tests --timeout 30 >"$f.out" 2>"$f.err" 3>&- 4>&- || rc=$?
  took=$((SECONDS - start))
  [ "$rc" = "$want" ] && ok "$n: exit $rc" || { bad "$n: exit $rc, wanted $want"; tail -5 "$f.err"; }
  [ "$took" -le 15 ] && ok "$n: ended after ${took}s" || bad "$n: took ${took}s"
  python3 -I -c 'import json, sys; sys.exit(not any(r["tool"] == "bash-n" for r in json.load(open(sys.argv[1]))))' "$f.out" 2>/dev/null && ok "$n: the finished rows are printed once" || bad "$n: not one list with the bash-n row"
  if [ -n "$named" ]; then grep -q "cut short by SIG$sig.*stopped at (some of its rows may be missing): $named; not run" "$f.err" && ! grep -q "analyzers ran:.*[ ,]${named}[,;]" "$f.err" && ok "$n: the cut line names the scanner" || bad "$n: the cut line does not name $named: $(grep -o 'stopped at[^;]*: [^;]*;' "$f.err")"
    grep -q 'cut short.*; not run.* tests$' "$f.err" && grep -q "^review_checks: NOT RUN: $named (run cut short by SIG$sig), all later scanners (run cut short" "$f.err" && ok "$n: the project's tests and the NOT RUN line are named too" || bad "$n: tests not named, or $(grep '^review_checks: NOT RUN' "$f.err")"
  else grep -q 'cut short' "$f.err" && bad "$n: a complete run is called cut short" || ok "$n: a complete run stays complete"; fi
  [ ! -s "$f.pid" ] || { kill -0 "$(cat "$f.pid")" 2>/dev/null && bad "$n: the scanner is still running" || ok "$n: the scanner is stopped"; }
  left=$(ls -A "$f" | grep -v "${KEPT:-^$}" || true); [ -z "$left" ] && ok "$n: nothing left in TMPDIR" || bad "$n: left in TMPDIR: $left"
}
cut_run kics TERM 143 kics   # a scanner that ignores TERM
cut_run syft INT 130 syft
cut_run go INT 130 fuzz      # the fuzz step runs in a process group of its own
cut_run read TERM 143 gitleaks
cut_run start TERM 143 gitleaks-history
cut_run fields TERM 143 ownership
cut_run report TERM 0
grep -q test-failed "$T/report-TERM.out" && bad "a project test that uses Ctrl-C fails in the hub" || ok "a project test that uses Ctrl-C passes in the hub"
# syft has finished (it writes its inventory and never enters the ran list) when the run is cut later
rm "$T/bin/syft"; cat >"$T/bin/syft" <<'SH'
#!/bin/sh
for a; do case $a in syft-json=*) echo '{"artifacts":[]}' >"${a#*=}" ;; esac; done
SH
chmod +x "$T/bin/syft"
KEPT='^review_sbom\.' cut_run go TERM 143 fuzz # the finished inventory is kept
line=$(grep 'cut short by SIGTERM, results' "$T/go-TERM.err" || true)
case "$line " in *"; not run "*" syft "*) bad "a finished scanner is named as not run" ;; *"; not run "*) ok "a finished scanner is not named as not run" ;; *) bad "no cut line" ;; esac
rm "$T/bin/syft"; ln -s kics "$T/bin/syft"
# the closing report of a cut run must not repeat the exploit-rank network lookup; a complete run still sees the setting
mkdir "$T/plain"; cd "$T/plain" # no manifest or Dockerfile: REVIEW_OFFLINE=0 finds nothing here to look up
"$REAL_GIT" init -q . && echo if >a.sh && "$REAL_GIT" add . && "$REAL_GIT" -c user.email=t@example.com -c user.name=t commit -qm base
rank_seen() { # rank_seen AT SIG WANTED_EXIT [SCANNER]
  : >"$T/rank.log"
  REVIEW_OFFLINE=0 REVIEW_EXPLOIT_RANK=1 RANK_LOG="$T/rank.log" cut_run "$@"
}
rank_seen report HUP 0
grep -qx 1 "$T/rank.log" && ok "a complete run ranks by exploitation" || bad "complete run: the report saw '$(cat "$T/rank.log")'"
rank_seen read HUP 129 gitleaks
[ "$(cat "$T/rank.log")" = unset ] && ok "a cut run makes no exploit-rank lookup" || bad "cut run: the report saw '$(cat "$T/rank.log")'"
cd "$T/repo"
rm -f "$T/bin/timeout"       # the perl fallback
cut_run kics INT 130 kics
# a normal run: the SBOM copy cannot be written, and standard output is closed
rm -f "$T/bin/mktemp"
cat >"$T/bin/mktemp" <<'SH'
#!/bin/sh
p=$("$REAL_MKTEMP" "$@") || exit
case $p in */review_sbom.*) "$REAL_CHMOD" 400 "$p" ;; esac
echo "$p"
SH
rm -f "$T/bin/syft" # a syft that writes an inventory, so that the hub reaches the copy
cat >"$T/bin/syft" <<'SH'
#!/bin/sh
for a; do case $a in syft-json=*) echo '{"artifacts":[]}' >"${a#*=}" ;; esac; done
SH
chmod +x "$T/bin/mktemp" "$T/bin/syft"; mkdir "$T/sbom"; rc=0
AT=none STUB_PID="$T/sbom.pid" PATH="$T/bin" TMPDIR="$T/sbom" DCR_USER_BIN='' bash "$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh" --full --timeout 30 >&- 2>"$T/sbom.err" 3>&- 4>&- || rc=$?
[ "$rc" = 0 ] && ok "a run with standard output closed exits 0" || bad "standard output closed: exit $rc"
left=$(ls -A "$T/sbom"); [ -z "$left" ] && grep -q 'syft (unparseable output)' "$T/sbom.err" && ok "a failed SBOM copy is removed" || bad "failed SBOM copy: left '$left', $(grep '^review_checks: NOT RUN' "$T/sbom.err")"
rm -f "$T/bin/mktemp"
[ -f "$T/keep" ] && [ -f "$T/keepdir/f" ] && ok "a path from the environment is never removed" || bad "a cut run removed a path from the environment"
[ ! -s "$FD_LOG" ] && ok "no git call holds a copy of the hub's output" || bad "git calls with a copy of the hub's output: $(sort -u "$FD_LOG" | head -3)"

# run-ci-tests.sh: a copy of the runner and its environment scrubber with one test that never cleans up
mkdir -p "$T/runner/scripts/ci-tests.d" "$T/runner/.claude/skills/agentic-delivery/scripts"
cp "$ROOT/scripts/run-ci-tests.sh" "$T/runner/scripts/"
cp "$ROOT/.claude/skills/agentic-delivery/scripts/scrub_env.sh" "$T/runner/.claude/skills/agentic-delivery/scripts/"
: >"$T/runner/scripts/ci-gates.sh"; : >"$T/runner/.banlist.txt" # the privacy step of the runner: nothing to scan here
printf 'mktemp -d "${TMPDIR:-/tmp}/leftover.XXXXXX" >"%s"\n' "$T/made" >"$T/runner/scripts/ci-tests.d/leaves.sh"
TMPDIR="$T/run" bash "$T/runner/scripts/run-ci-tests.sh" >"$T/out2" 2>&1 || true
if [ -s "$T/made" ]; then ok "the runner ran the stub test"; else bad "the stub test never ran"; tail -5 "$T/out2"; fi
left=$(ls -A "$T/run"); [ -z "$left" ] && ok "the test run left nothing in TMPDIR" || bad "the test run left in TMPDIR: $left"
exit "$fail"
