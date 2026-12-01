#!/usr/bin/env bash
# Tests scripts/union-check.sh ($UC overrides the script under test) on a throwaway fixture repo: union-only, head-alone,
# CONFLICT, the fail-closed cases (bad/duplicate head, bad --gates, gpgsign, colliding head names, unpinned), and the
# leave-one-out partner lines for a union-only failure (`<gate> FAIL <head> with <partners>`, incl. an unrelated head).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
W="$(mktemp -d "${TMPDIR:-/tmp}/uc-test.XXXXXX")"
trap 'rm -rf "$W"' EXIT
export TMPDIR="$W" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
R="$W/repo"; mkdir "$R"; cd "$R"
git init -q -b main; git config user.name t; git config user.email t@example.com
echo one >a.txt; git add -A; git commit -qm base
base="$(git rev-parse HEAD)"
git checkout -q -b ha "$base"; echo x1 >x1; git add -A; git commit -qm ha
git checkout -q -b hb "$base"; echo x2 >x2; echo y >y; git add -A; git commit -qm hb
git checkout -q -b hc "$base"; echo two >a.txt; git add -A; git commit -qm hc
git checkout -q ha; echo three >a.txt; git add -A; git commit -qm ha2
# pair fails only when both x1 (ha) and x2 (hb) exist; solo fails whenever hb's y exists
printf 'pair\ttest ! \\( -e x1 -a -e x2 \\)\nsolo\ttest ! -e y\nok\ttrue\n' >"$W/gates.tsv"
UC="${UC:-$ROOT/scripts/union-check.sh}"
rc=0; out="$(bash "$UC" --base "$base" --gates "$W/gates.tsv" ha hb hc 2>&1)" || rc=$?
fail=0
chk() { if grep -qE "$2" <<<"$out"; then echo "PASS  $1"; else echo "FAIL  $1"; echo "$out" >&2; fail=1; fi; }
chk "union-only failure named" '^pair FAIL union-only$'
chk "head-alone failure names the head" '^solo FAIL hb$'
chk "conflicting head reported" '^CONFLICT hc$'
chk "passing gate not pinned" '^ok rc=0$'
chk "partner line names hb for ha" '^pair FAIL ha with hb$'
chk "partner line names ha for hb" '^pair FAIL hb with ha$'
[ "$rc" -eq 1 ] && echo "PASS  rc=1 on failure" || { echo "FAIL  rc=$rc"; fail=1; }
# run ARGS... -> sets out, rc (stdout+stderr)
run() { rc=0; out="$(bash "$UC" --base "$base" "$@" 2>&1)" || rc=$?; }
rc2() { run "${@:2}"; if [ "$rc" -eq 2 ]; then echo "PASS  $1 exits 2"; else echo "FAIL  $1: rc=$rc"; echo "$out" >&2; fail=1; fi; }
printf 'ok\ttrue\n' >"$W/ok.tsv"
rc2 "unknown head" --gates "$W/ok.tsv" ha nosuchhead
rc2 "duplicate head" --gates "$W/ok.tsv" ha ha
rc2 "missing gates file" --gates "$W/none.tsv" ha
: >"$W/empty.tsv"; printf '# only a comment\n' >"$W/comment.tsv"
rc2 "empty gates file" --gates "$W/empty.tsv" ha
rc2 "comment-only gates file" --gates "$W/comment.tsv" ha
printf 'bad false\n' >"$W/notab.tsv"
rc2 "gate line without TAB" --gates "$W/notab.tsv" ha
printf 'bad\t\n' >"$W/nocmd.tsv"
rc2 "gate with empty command" --gates "$W/nocmd.tsv" ha
chmod 000 "$W/ok.tsv"
[ -r "$W/ok.tsv" ] || rc2 "unreadable gates file" --gates "$W/ok.tsv" ha
chmod 600 "$W/ok.tsv"
# gpgsign=true with an unusable signer must not turn every head into a false CONFLICT
printf '[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = /usr/bin/false\n' >"$W/gpg.conf"
GIT_CONFIG_GLOBAL="$W/gpg.conf" run --gates "$W/ok.tsv" ha
chk "gpgsign=true does not conflict heads" '^ok rc=0$'
# head names that sanitize to the same string must each get their own pin tree
git checkout -q -b a/b "$base"; echo x >p; git add -A; git commit -qm p
git checkout -q -b a_b "$base"; echo y >y; git add -A; git commit -qm q
printf 'solo\ttest ! -e y\n' >"$W/solo.tsv"
run --gates "$W/solo.tsv" a/b a_b
chk "colliding head names both pinned" '^solo FAIL a_b$'
! grep -q 'pin tree failed' <<<"$out" && echo "PASS  no pin tree failure" || { echo "FAIL  pin tree failed"; fail=1; }
# an unrelated head hd (adds z) is never named; alt needs x1 plus x2 or z, so only ha is needed and its partner is not unique
git checkout -q -b hd "$base"; echo z >z; git add -A; git commit -qm hd
printf 'pair\ttest ! \\( -e x1 -a -e x2 \\)\nalt\ttest ! \\( -e x1 -a \\( -e x2 -o -e z \\) \\)\n' >"$W/alt.tsv"
run --gates "$W/alt.tsv" ha hb hd
chk "unrelated head: pair names ha" '^pair FAIL ha with hb$'
chk "unrelated head: pair names hb" '^pair FAIL hb with ha$'
! grep -q '^pair FAIL hd' <<<"$out" && echo "PASS  pair does not name hd" || { echo "FAIL  pair named hd"; fail=1; }
chk "alt names ha with another head" '^alt FAIL ha with another head$'
! grep -qE '^alt FAIL (hb|hd)' <<<"$out" && echo "PASS  alt names neither hb nor hd" || { echo "FAIL  alt named hb/hd"; echo "$out" >&2; fail=1; }
# a pin tree that cannot be built prints FAIL unpinned, rc 1
printf 'boom\tmkdir -p "$TMPDIR/pin-base" && touch "$TMPDIR/pin-base/x"; exit 1\n' >"$W/unpin.tsv"
run --gates "$W/unpin.tsv" ha
chk "unbuildable pin tree reported unpinned" '^boom FAIL unpinned$'
[ "$rc" -eq 1 ] && echo "PASS  unpinned rc=1" || { echo "FAIL  unpinned rc=$rc"; fail=1; }
exit "$fail"
