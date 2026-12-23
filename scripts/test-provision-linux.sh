#!/usr/bin/env bash
# provision_tools.sh on Linux x86_64 without Homebrew: the printed line installs the seven main scanners (four pinned downloads, checksum
# compared before anything is unpacked or run; semgrep, bandit and ruff through pipx, uv or one virtual environment), a failing tool leaves
# no file behind and stops nothing else, other processors get no download, and the pin table matches ci.yml as text. Hermetic: stub uname,
# curl, pipx, uv, python3 and fake archives under env -i in a throwaway HOME; nothing is installed or downloaded. PROVISION overrides the
# script under test (to measure an older version). The run with real downloads is scripts/test-provision-linux-real.sh.
# shellcheck disable=SC2016
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
P=${PROVISION:-$ROOT/.claude/skills/deep-code-review/scripts/provision_tools.sh}
CI=$ROOT/.github/workflows/ci.yml
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-plinux.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap '[ -n "$T" ] && rm -rf "$T"' EXIT; fail=0
ok() { echo "ok - $1"; }; bad() { echo "FAIL - $1"; fail=1; }
MAIN="gitleaks trufflehog semgrep trivy osv-scanner bandit ruff"
BASH_BIN=$(type -P bash)
mkdir "$T/farm" "$T/fx" "$T/tmp" "$T/proj"
for c in awk basename bash cat chmod cp cut date dirname env find git grep gzip head install ln ls mkdir mktemp mv paste readlink rm rmdir sed sha256sum sort tail tr wc xargs; do
  p=$(type -P "$c") || continue
  printf '#!/bin/sh\nexec %s "$@"\n' "$p" >"$T/farm/$c"; chmod +x "$T/farm/$c"
done
# rm may be a guard shim that runs the next rm on PATH: keep it, with its own folder first and the system rm next
RM=$(type -P rm)
printf '#!/bin/sh\nPATH=%s:/bin:/usr/bin exec %s "$@"\n' "$(dirname "$RM")" "$RM" >"$T/farm/rm"
TAR=$(type -P tar)
printf '#!/bin/sh\necho "$*" >>"%s/tar.log"; exec %s "$@"\n' "$T" "$TAR" >"$T/farm/tar"
printf '#!/bin/sh\n[ "${1:-}" = -m ] && { echo "${FAKE_ARCH:-x86_64}"; exit 0; }; echo Linux\n' >"$T/farm/uname"
# curl: serve $T/fx/<url basename> to -o FILE; anything else (no fixture) fails like a 404
printf '#!/bin/sh\no=; u=; while [ $# -gt 0 ]; do case $1 in -o) o=$2; shift ;; http*) u=$1 ;; esac; shift; done\n[ -f "%s/fx/${u##*/}" ] && cp "%s/fx/${u##*/}" "$o"\n' "$T" "$T" >"$T/farm/curl"
# installers write a stub binary for each package: pipx and `uv tool` into ~/.local/bin, `python3 -m venv` a venv whose pip does
mk='n=${p%%==*}; mkdir -p "$D"; printf "#!/bin/sh\n" >"$D/$n"; chmod +x "$D/$n"'
mkdir "$T/pipx" "$T/uv" "$T/py"
printf '#!/bin/sh\np=$2; D=$HOME/.local/bin; %s\n' "$mk" >"$T/pipx/pipx"
printf '#!/bin/sh\np=$3; D=$HOME/.local/bin; %s\n' "$mk" >"$T/uv/uv"
cat >"$T/py/python3" <<PY
#!/bin/sh
case "\$*" in
  *ensurepip*) [ -z "\${NO_VENV:-}" ] ;;
  "-m venv "*) [ -z "\${NO_VENV:-}" ] || exit 1; mkdir -p "\$3/bin"; printf '#!/bin/sh\np=\$2; D=\${0%%/*}; %s\n' '$mk' >"\$3/bin/pip"; chmod +x "\$3/bin/pip" ;;
  *) exit 1 ;;
esac
PY
chmod +x "$T"/farm/* "$T"/pipx/pipx "$T"/uv/uv "$T"/py/python3

H=$T/h
run() { env -i HOME="$H" PATH="$XP$T/py:$T/farm" DCR_CACHE_ROOT="$T/cache" TMPDIR="$T/tmp" ${ENVX[@]+"${ENVX[@]}"} "$@"; }
new() { rm -rf "$H" "$T/tar.log"; mkdir -p "$H"; XP=${1:+$T/$1:}; ENVX=(); }
listing() { run "$BASH_BIN" "$P" "$T/proj" 2>&1; }
line() { run "$BASH_BIN" "$P" --print "$T/proj" 2>"$T/err"; }
found() { local n=0 t; for t in $MAIN; do [ -x "$H/.local/bin/$t" ] && n=$((n + 1)); done; echo "$n"; }

# fake release assets, named as the real ones
pins=$(sed -n "s/^pins='//; s/'$//; /^[a-z-]* [0-9.]* [0-9a-f]\{64\} https:/p" "$P")
fake() { # BIN URL
  local f=$T/fx/${2##*/}; mkdir -p "$T/mk"; printf '#!/bin/sh\necho %s\n' "$1" >"$T/mk/$1"; chmod +x "$T/mk/$1"
  case $2 in *.tar.gz) (cd "$T/mk" && "$TAR" -czf "$f" "$1") ;; *) cp "$T/mk/$1" "$f" ;; esac
}
while read -r b _ _ u; do [ -z "$b" ] || fake "$b" "$u"; done <<<"$pins"

# run the printed line with every pinned sum replaced by the fixture's sum (BAD=bin keeps the real sum, so that file does not match)
run_line() {
  local l b s u
  l=$(line)
  while read -r b _ s u; do
    [ -z "$b" ] || [ "$b" = "${BAD:-}" ] || l=${l//$s/$(sha256sum <"$T/fx/${u##*/}" | cut -d' ' -f1)}
  done <<<"$pins"
  run "$BASH_BIN" -c "$l" >"$T/out" 2>&1 || true
}

new pipx
o=$(listing); echo "counts - missing through brew: $(grep -c '(brew install ' <<<"$o" || true)"
first=$(line); run_line
echo "counts - FAILED lines: $(grep -c '^FAILED' "$T/out" || true); 'not found': $(grep -c 'brew: command not found' "$T/out" || true); main scanners installed: $(found)/7"
[ "$(found)" = 7 ] && ok "pipx: the printed line installs all 7 main scanners" || { bad "pipx: $(found)/7"; tail -15 "$T/out"; }
! grep -q 'brew install' <<<"$first" && ok "no brew command is printed without brew" || bad "brew command printed"
[ -z "$(ls "$T/tmp")" ] && ok "no downloaded file is left" || bad "left in tmp: $(ls "$T/tmp")"
grep -qF -- "curl --proto '=https' --tlsv1.2 " <<<"$first" && ok "downloads refuse anything but https" || bad "https flags are gone"
! grep -qE '(trivy|osv-scanner): (command )?not found' "$T/out" && ok "the cache part finds the new trivy and osv-scanner" || bad "new tools are not on PATH in the same line"
mkdir "$T/proj2"; l=$(run "$BASH_BIN" "$P" --print "$T/proj2" 2>/dev/null); run "$BASH_BIN" -c "$l" >"$T/out" 2>&1 || true # second project, ~/.local/bin not on PATH
! grep -qE '(trivy|osv-scanner): (command )?not found' "$T/out" && ok "a later line for another project finds them too" || bad "second project: installed tools are not on PATH"

# nothing is unpacked or run before the checksum matched; a failing tool leaves no file and stops nothing
new pipx; line >/dev/null; line=$(line); run "$BASH_BIN" -c "$line" >"$T/out" 2>&1 || true # real sums: every fake file mismatches
n=0; for b in gitleaks trufflehog trivy osv-scanner; do grep -qx "FAILED $b" "$T/out" && [ ! -e "$H/.local/bin/$b" ] && n=$((n + 1)); done
[ "$n" = 4 ] && [ ! -e "$T/tar.log" ] && [ -z "$(ls "$T/tmp")" ] && [ -x "$H/.local/bin/ruff" ] \
  && ok "wrong checksum: 4 FAILED, tar never called, no file left, the next tools still install" || { bad "checksum guard ($n)"; tail -15 "$T/out"; }
new pipx; BAD=trivy; run_line; BAD=
grep -qx 'FAILED trivy' "$T/out" && [ ! -e "$H/.local/bin/trivy" ] && [ "$(found)" = 6 ] && ok "one bad download: the other 6 install" || bad "one bad download: $(found)"

new uv; l=$(line); run_line
[ "$(found)" = 7 ] && grep -qF 'uv tool install "$f"' <<<"$l" && ! grep -q 'pipx install' <<<"$l" && ok "no pipx: uv tool install" || { bad "uv: $(found)/7"; tail -15 "$T/out"; }
new; run_line
[ "$(found)" = 7 ] && [ -L "$H/.local/bin/semgrep" ] && ok "no pipx, no uv: one virtual environment" || { bad "venv: $(found)/7"; tail -15 "$T/out"; }
new; ENVX=(NO_VENV=1); o=$(listing)
[ "$(grep -cE '^BLOCKED  (semgrep|bandit|ruff) .*python3 or its venv module is missing' <<<"$o")" = 3 ] && ok "python3-venv missing is said" || { bad "python3-venv message"; grep -E 'semgrep|bandit|ruff' <<<"$o"; }
new pipx; mkdir "$T/nocurl"; for c in "$T"/farm/*; do [ "${c##*/}" = curl ] || ln -s "$c" "$T/nocurl/"; done
o=$(env -i HOME="$H" PATH="$T/pipx:$T/nocurl" DCR_CACHE_ROOT="$T/cache" TMPDIR="$T/tmp" "$BASH_BIN" "$P" "$T/proj" 2>&1)
[ "$(grep -cE '^BLOCKED  (gitleaks|trufflehog|trivy|osv-scanner) \(needs curl' <<<"$o")" = 4 ] && ok "no curl: said before anything runs" || { bad "no curl"; grep -E 'gitleaks|trivy' <<<"$o"; }
new pipx; ENVX=(FAKE_ARCH=aarch64); l=$(line)
grep -q '^note: brew not found.*No pinned download exists for this processor (aarch64)\.' "$T/err" && ! grep -q 'releases/download' <<<"$l" && grep -q 'brew install' <<<"$l" \
  && ok "another processor: today's line plus one sentence, no download" || { bad "aarch64"; cat "$T/err"; }

# the pin table (address, version, checksum) is the one ci.yml verifies, compared as text in every place ci.yml names one of them
only() { [ -n "$1" ] && ! grep -qvxF -- "$2" <<<"$1"; } # FOUND-LINES WANT: at least one line, and no other value
n=0
while read -r b v s u; do
  [ -n "$b" ] || continue; n=$((n + 1))
  f=${u##*/}; repo=${u#https://github.com/}; repo=${repo%%/releases/*}
  vers=$( (grep -oE "(^|[^a-z-])$b[_ ]v?[0-9]+\.[0-9]+\.[0-9]+" "$CI"; grep -oE "github\.com/$repo/[^ \"]*/(download|tags)/v[0-9]+\.[0-9]+\.[0-9]+" "$CI") | grep -oE '[0-9]+\.[0-9]+\.[0-9]+$')
  sums=$(grep -oE "[0-9a-f]{64} +${f//$v/[0-9.]+}" "$CI" | cut -d' ' -f1)
  grep -qF -- "$u" "$CI" && [[ $u == *"/v$v/"* ]] && only "$vers" "$v" && only "$sums" "$s" && ok "$b $v: every version and checksum in ci.yml is this one" || bad "$b $v drifted from ci.yml"
done <<<"$pins"
[ "$n" = 4 ] && ok "four pins" || bad "$n pins, want 4"
for t in semgrep:semgrep bandit:requirements ruff:requirements; do
  b=${t%:*}; f=$ROOT/scripts/real-hub-requirements-semgrep.txt; [ "${t#*:}" = semgrep ] || f=$ROOT/scripts/real-hub-requirements.txt
  v=$(sed -n "s/^$b pipx $b==\([0-9.]*\).*/\1/p; s/^tools='$b pipx $b==\([0-9.]*\).*/\1/p" "$P")
  [ -n "$v" ] && grep -q "^$b==$v " "$f" && ok "$b $v matches the CI requirements file" || bad "$b '$v' drifted from ${f##*/}"
done
exit "$fail"
