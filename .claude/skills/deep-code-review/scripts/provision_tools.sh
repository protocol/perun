#!/usr/bin/env bash
# provision_tools.sh [--print] [DIR] — make review_checks.sh scanners actually run. The agent sandbox denies the network and installs, so
# the tools and their offline caches are provisioned ONCE by the owner, outside the sandbox.
# Default (dry run): list the scanner binaries not on PATH and the cold caches (trivy DB, osv-scanner offline DB, local semgrep p/default
# snapshot). Installs nothing, writes nothing, exit 0.
# --print: emit ONE copy-paste line (type it yourself outside the sandbox, with the `!` prefix) that installs what is missing (brew, brew --cask on macOS only, pipx, gem;
# pins are unverified, see tool-hub.md; brew formulae cannot be pinned) and warms the cold caches; it ends with this script's
# dry run so the result is visible. Nothing missing or cold: a `# nothing to provision` comment. DIR (default: the current dir) is the
# project whose root lockfiles osv-scanner downloads offline databases for (one per ecosystem found there). A DIR given on the command line
# always re-downloads, so `--print OTHER_DIR` adds the ecosystems OTHER_DIR needs.
# --cache trivy|osv|semgrep: internal, used by review_checks.sh. Print where that cache lives and exit 0 when it holds data, else print nothing, exit 1.
# Linux x86_64 without brew: no brew line is printed. The line downloads gitleaks, trufflehog, trivy and osv-scanner into ~/.local/bin from the
# `pins` table (the releases ci.yml verifies) and compares each sha256 before anything is unpacked or run; a failure prints FAILED and leaves no
# file. The pipx tools go to pipx, else `uv tool`, else (semgrep, bandit and ruff only) one virtual environment. Other processors keep the brew line.
# Caches are the tools' own (trivy and osv-scanner use the OS user cache dir; the semgrep snapshot is ours, under dcr-tools/). Overrides:
# REVIEW_TRIVY_CACHE (else TRIVY_CACHE_DIR), REVIEW_OSV_DB_DIR (else OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY), DCR_CACHE_ROOT (the user cache dir).
# A tool found only in ~/.local/bin (pipx, `uv tool`; DCR_USER_BIN overrides, empty disables) counts as installed: review_checks.sh adds that dir to PATH.
# ponytail: a cache counts as warm when its marker file exists (trivy.db, any osv ecosystem zip, a semgrep snapshot with a `rules:` key); no per-ecosystem check.
# --age trivy|osv DIR: print the advisory DB age in whole days (trivy db/metadata.json UpdatedAt, OLDEST osv *.zip mtime), exit 1 when unreadable.
# --cache trivy-dir|trivy-cmd: the trivy cache dir (warm or not) and the command that warms it.
# Warm is not fresh: review_checks.sh compares that age with REVIEW_ADVISORY_MAX_AGE_DAYS (default 7) and adds a not-checked row for an older DB.
set -euo pipefail
usage() { echo "usage: provision_tools.sh [--print] [DIR] | --cache trivy|osv|semgrep | --age trivy|osv DIR" >&2; exit 2; }
# the OS user cache dir, as Go's os.UserCacheDir (trivy and osv-scanner are Go): Darwin ignores XDG_CACHE_HOME
case $(uname) in Darwin) ucd=${HOME:-/nonexistent}/Library/Caches ;; *) ucd=${XDG_CACHE_HOME:-${HOME:-/nonexistent}/.cache} ;; esac
ucd=${DCR_CACHE_ROOT:-$ucd}
tvd=${REVIEW_TRIVY_CACHE:-${TRIVY_CACHE_DIR:-$ucd/trivy}}
osvd=${REVIEW_OSV_DB_DIR:-${OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY:-$ucd}}
sgf=$ucd/dcr-tools/semgrep/p-default.yml
anyf() { [ -n "$(find "$@" 2>/dev/null | head -n1)" ]; } # any non-empty file matching the find expression
trivy_warm() { anyf "$tvd" -maxdepth 2 -name trivy.db -size +0; }
osv_warm() { anyf "$osvd/osv-scalibr" "$osvd/osv-scanner" -maxdepth 2 -name '*.zip' -size +0; } # v2.x caches under osv-scalibr/, older and the docs say osv-scanner/
sg_warm() { grep -q '^rules:' "$sgf" 2>/dev/null; } # a semgrep config always has a top-level `rules:`; an empty file or an error page is cold
pr=0 dir=. dirset=0 cm=
while [ $# -gt 0 ]; do case "$1" in
  --print) pr=1 ;;
  --cache) cm=${2:-}; [ $# -ge 2 ] || usage; shift ;;
  --age) [ $# -ge 3 ] || usage
    exec python3 -I -c 'import sys, glob, json, time, calendar, os
k, d = sys.argv[1:3]
try:
    if k == "trivy": t = calendar.timegm(time.strptime(json.load(open(d + "/db/metadata.json"))["UpdatedAt"][:19], "%Y-%m-%dT%H:%M:%S"))
    elif k == "osv":  # the OLDEST zip at any depth sets the age (one refreshed ecosystem must not hide stale ones); under osv-scalibr/osv-scanner when present, so a whole user cache dir is never walked
        r = [os.path.join(d, s) for s in ("osv-scalibr", "osv-scanner") if os.path.isdir(os.path.join(d, s))] or [d]
        t = min(os.path.getmtime(os.path.join(a, f)) for x in r for a, _, fs in os.walk(x) for f in fs if f.endswith(".zip"))
    else: sys.exit(2)
except Exception: sys.exit(1)
print(max(0, int((time.time() - t) // 86400)))' "$2" "$3" ;;
  -*) usage ;;
  *) dir=$1 dirset=1 ;;
esac; shift; done
q() { printf '%q' "$1"; }
# trivy's DB download reads ~/.docker/config.json and fails when its credsStore names a missing helper; an empty DOCKER_CONFIG dir avoids that
trivy_cmd() { local ed=$ucd/dcr-tools/docker-config-empty; echo "mkdir -p $(q "$ed") && DOCKER_CONFIG=$(q "$ed") trivy --cache-dir $(q "$tvd") fs --download-db-only"; }
case "$cm" in
  "") ;;
  trivy-dir) echo "$tvd"; exit 0 ;; # where trivy's DB lives, warm or not: the one dir review_checks.sh scans with and age-checks
  trivy-cmd) trivy_cmd; exit 0 ;;   # the command that warms it (also the COLD line of the dry run)
  trivy) if trivy_warm; then echo "$tvd"; else exit 1; fi; exit 0 ;;
  osv) if osv_warm; then echo "$osvd"; else exit 1; fi; exit 0 ;;
  semgrep) if sg_warm; then echo "$sgf"; else exit 1; fi; exit 0 ;;
  *) usage ;;
esac
[ -d "$dir" ] || { echo "provision_tools: not a directory: $dir" >&2; exit 2; }
dir=$(cd "$dir" && pwd)
exec 3>&1; [ "$pr" = 0 ] || exec 1>&2 # --print: stdout carries only the one owner line, the listing goes to stderr
self=$(cd "$(dirname "$0")" && pwd)/$(basename "$0")
# binary installer spec: BIN how SPEC. how = brew|cask|pipx|gem (SPEC is the package), cmd (SPEC is the whole install command: cargo, go, npm,
# dotnet, composer, mix, uv) or blocked (SPEC is the reason no install line is printed). Every review_checks.sh --list-tools name is covered here or listed with a reason in scripts/test-provision-covers-list-tools.sh.
tools='gitleaks brew gitleaks
trufflehog brew trufflehog
semgrep pipx semgrep==1.186.0
trivy brew trivy
osv-scanner brew osv-scanner
actionlint brew actionlint
zizmor pipx zizmor==1.33.1
bandit pipx bandit==1.9.4
scorecard brew scorecard
gosec brew gosec
grype brew grype
checkov pipx checkov==3.4.6
hadolint brew hadolint
ruff pipx ruff==0.17.6
syft brew syft
kube-linter brew kube-linter
kube-score brew kube-score
tflint brew terraform-linters/tap/tflint
staticcheck brew staticcheck
brakeman gem brakeman -v 8.1.0
kics brew kics
licensee brew licensee
cosign brew cosign
nuclei brew nuclei
ansible-lint pipx ansible-lint==26.11.0
cfn-lint pipx cfn-lint==1.60.1
detect-secrets pipx detect-secrets==1.5.0
flawfinder brew flawfinder
guarddog pipx guarddog==3.2.0
mobsfscan pipx mobsfscan==1.2.0
njsscan pipx njsscan==1.0.2
pyflakes pipx pyflakes==4.1.0
slither brew slither-analyzer
codeql cask codeql
cppcheck brew cppcheck
jq brew jq
kubescape brew kubescape
pmd brew pmd
shellcheck brew shellcheck
tfsec brew tfsec
node brew node
go brew go
bundler-audit gem bundler-audit -v 0.9.3
rubocop gem rubocop -v 1.92.3
cargo-audit brew cargo-audit
cargo-deny brew cargo-deny
govulncheck brew govulncheck
retire cmd npm install -g retire@6.1.1
solhint cmd npm install -g solhint@6.2.5
tsc cmd npm install -g typescript@7.0.2
devskim cmd dotnet tool install --global Microsoft.CST.DevSkim.CLI --version 1.0.103
psalm cmd composer global require vimeo/psalm:7.10.0
sobelow cmd mix escript.install --force hex sobelow 0.19.0
opengrep blocked no Homebrew formula and the upstream installer is an unpinned script on main with no checksummed release pin verified: install it yourself from a release you verified
uv brew uv
skillspector cmd uv tool install git+https://github.com/NVIDIA/skillspector.git@e2674da339b0bddc6e565d059c0577c6d9cd25da'
# BIN VERSION SHA256 URL, Linux x86_64; scripts/test-provision-linux.sh fails when a row differs from ci.yml
pins='gitleaks 8.30.1 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz
trufflehog 3.99.9 12050095c8063bf4d34f9f6cbce6ba9fa8d0deea9d503d0570364feba093658e https://github.com/trufflesecurity/trufflehog/releases/download/v3.99.9/trufflehog_3.99.9_linux_amd64.tar.gz
trivy 0.76.2 bc0fc726e017b8927a62b2d3531d7a84ee01769daf5c99ed866dced54089fdbf https://github.com/aquasecurity/trivy/releases/download/v0.76.2/trivy_0.76.2_Linux-64bit.tar.gz
osv-scanner 2.7.1 fb7dab19a8bd9bbe5c3189f09d4b7ee1820c9553a23bac202648a56efd2f6ee8 https://github.com/google/osv-scanner/releases/download/v2.7.1/osv-scanner_linux_amd64'
nob=0 lin=0 nopin= # nob: Linux without brew; lin: and on x86_64, where the pins apply
if [ "$(uname)" = Linux ] && ! command -v brew >/dev/null; then
  case $(uname -m) in x86_64|amd64) nob=1 lin=1 ;; *) nopin=" No pinned download exists for this processor ($(uname -m))." ;; esac
fi
lb=${DCR_USER_BIN-${HOME:-/nonexistent}/.local/bin} # pipx and `uv tool` install here; a sandboxed PATH may lack it
# dotnet/composer/mix installs land in their own dirs; probe them too (same dirs review_checks.sh adds to PATH; empty DCR_USER_BIN disables all)
dirs=(); [ -z "$lb" ] || for d in "$lb" "${HOME:-/nonexistent}/.dotnet/tools" "${HOME:-/nonexistent}/.composer/vendor/bin" "${HOME:-/nonexistent}/.config/composer/vendor/bin" "${HOME:-/nonexistent}/.mix/escripts"; do [ -d "$d" ] && dirs+=("$d"); done
have() { local d; for d in ${dirs[@]+"${dirs[@]}"}; do [ -x "$d/$1" ] && { echo "$d"; return 0; }; done; return 1; }
miss=0 cold=0 brew=() cask=() pipx=() gem=() oth=() othb=() fix=() dl=() uvt=() venv=()
while read -r bin how spec; do
  if command -v "$bin" >/dev/null; then echo "ok       $bin"; continue; fi
  if d=$(have "$bin"); then echo "ok       $bin ($d/$bin, not on PATH; review_checks.sh adds $d)"; continue; fi
  # a cmd entry needs its own toolchain (first word of the command); without it the line would fail, so name the blocker instead
  if [ "$how" = blocked ]; then echo "BLOCKED  $bin ($spec)"; miss=$((miss + 1)); continue; fi
  if [ "$how" = cask ] && [ "$(uname)" != Darwin ]; then echo "BLOCKED  $bin (cask install is macOS-only: install it yourself)"; miss=$((miss + 1)); continue; fi
  tc=${spec%% *}; [ "$tc" != npm ] || tc=node # npm ships with Homebrew's node
  if [ "$how" = cmd ] && ! command -v "$tc" >/dev/null && ! have "$tc" >/dev/null && [[ " ${brew[*]-} " != *" $tc "* ]]; then echo "BLOCKED  $bin (needs $tc: install it first, then re-run)"; miss=$((miss + 1)); continue; fi
  if [ "$lin" = 1 ] && [ "$how" = brew ]; then
    read -r v sum url <<<"$(awk -v b="$bin" '$1 == b { print $2, $3, $4 }' <<<"$pins")"
    if [ -n "$url" ] && ! command -v curl >/dev/null; then echo "BLOCKED  $bin (needs curl: install it first, then re-run)"
    elif [ -n "$url" ]; then echo "MISSING  $bin (download $v, sha256 checked)"; dl+=("dcr_get $bin $sum $url")
    else echo "MISSING  $bin (no pinned download: install it with Homebrew or its own installer)"; fi
    miss=$((miss + 1)); continue
  fi
  if [ "$lin" = 1 ] && [ "$how" = pipx ] && ! command -v pipx >/dev/null; then
    miss=$((miss + 1))
    if command -v uv >/dev/null || have uv >/dev/null; then echo "MISSING  $bin (uv tool install $spec)"; uvt+=("$spec"); continue; fi
    case $bin in semgrep|bandit|ruff) ;; *) echo "BLOCKED  $bin (needs pipx or uv: install one, then re-run)"; continue ;; esac
    if python3 -c 'import venv, ensurepip' >/dev/null 2>&1; then echo "MISSING  $bin (pip install $spec in a virtual environment)"; venv+=("$spec")
    else echo "BLOCKED  $bin (python3 or its venv module is missing: install it, for example \`sudo apt install python3-venv\`, or install pipx, then re-run)"; fi
    continue
  fi
  if [ "$how" = cmd ]; then echo "MISSING  $bin (run: $spec)"; else echo "MISSING  $bin ($how install $spec)"; fi; miss=$((miss + 1))
  case $how in brew) brew+=("$spec") ;; cask) cask+=("$spec") ;; gem) gem+=("$spec") ;; cmd) oth+=("$spec"); othb+=("$bin") ;; *) pipx+=("$spec") ;; esac
done <<<"$tools"
[ ${#gem[@]} -eq 0 ] || [ "$nob" = 1 ] || brew=(ruby ${brew[@]+"${brew[@]}"})
[ ${#pipx[@]} -eq 0 ] || command -v pipx >/dev/null || brew=(pipx ${brew[@]+"${brew[@]}"})
[ ${#brew[@]} -eq 0 ] && [ ${#cask[@]} -eq 0 ] && [ "$nob${gem[0]+g}" != 1g ] || command -v brew >/dev/null || echo "note: brew not found; install Homebrew (https://brew.sh) or use each tool's own installer${gem[0]+"; without it the gem rows fall back to the system ruby, which is too old and may fail"}${nopin:+.$nopin}"
cache() { # NAME WARM-FN PATH COMMAND [FORCE]
  if [ -z "${5:-}" ] && "$2"; then echo "warm     $1 ($3)"; else echo "COLD     $1 ($3)"; cold=$((cold + 1)); fix+=("$4"); fi
}
cache "trivy DB" trivy_warm "$tvd" "$(trivy_cmd)"
cache "osv-scanner offline DB" osv_warm "$osvd" "OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY=$(q "$osvd") osv-scanner --offline-vulnerabilities --download-offline-databases $(q "$dir")" "$([ "$dirset" = 0 ] || echo force)"
cache "semgrep p/default snapshot" sg_warm "$sgf" "mkdir -p $(q "$(dirname "$sgf")") && curl -fsSL https://semgrep.dev/c/p/default -o $(q "$sgf.part") && mv $(q "$sgf.part") $(q "$sgf")"
echo "provision_tools: $miss missing, $cold cold; nothing was installed or downloaded (--print emits the one line to run yourself)"
[ "$pr" = 1 ] || exit 0
cmd=()
ub=${lb:-${HOME:-/nonexistent}/.local/bin}
if [ $((${#dl[@]} + ${#uvt[@]} + ${#venv[@]} + lin * ${#fix[@]})) -gt 0 ]; then cmd+=("mkdir -p $(q "$ub"); export PATH=$(q "$ub"):\"\$PATH\""); fi
if [ ${#dl[@]} -gt 0 ]; then
  # dcr_get BIN SHA256 URL: download into a new temp dir, compare the checksum, only then unpack and install; the EXIT trap removes the temp dir
  cmd+=("dcr_get() ( t=\$(mktemp -d \"\${TMPDIR:-/tmp}/dcr-get.XXXXXX\") || { echo \"FAILED \$1\"; exit; }; trap 'rm -rf \"\$t\"' EXIT; curl --proto '=https' --tlsv1.2 --retry 3 -fsSL -o \"\$t/dl\" \"\$3\" && echo \"\$2  \$t/dl\" | sha256sum -c - >/dev/null && case \$3 in *.tar.gz) tar -xzf \"\$t/dl\" -C \"\$t\" \"\$1\" ;; *) mv \"\$t/dl\" \"\$t/\$1\" ;; esac && install -m 0755 \"\$t/\$1\" $(q "$ub")/\"\$1\" || echo \"FAILED \$1\" )")
  cmd+=("${dl[@]}")
fi
[ ${#uvt[@]} -eq 0 ] || cmd+=("for f in ${uvt[*]}; do uv tool install \"\$f\" || echo \"FAILED \$f\"; done")
if [ ${#venv[@]} -gt 0 ]; then
  vd=${HOME:-/nonexistent}/.local/share/dcr-tools/venv
  cmd+=("python3 -m venv $(q "$vd") || echo 'FAILED virtual environment (is python3-venv installed?)'")
  cmd+=("for f in ${venv[*]}; do n=\${f%%==*}; $(q "$vd")/bin/pip install \"\$f\" && ln -sf $(q "$vd")/bin/\"\$n\" $(q "$ub")/ || echo \"FAILED \$n\"; done")
  # semgrep starts pysemgrep from PATH
  [[ " ${venv[*]} " != *" semgrep=="* ]] || cmd+=("[ ! -x $(q "$vd")/bin/pysemgrep ] || ln -sf $(q "$vd")/bin/pysemgrep $(q "$ub")/")
fi
# every package installs on its own, so one unknown name or failed install prints FAILED and does not stop the rest; groups join with ;
[ ${#brew[@]} -eq 0 ] || cmd+=("for f in ${brew[*]}; do brew install \"\$f\" || echo \"FAILED \$f\"; done")
[ ${#cask[@]} -eq 0 ] || cmd+=("if [ \"\$(uname)\" = Darwin ]; then for f in ${cask[*]}; do brew install --cask \"\$f\" || echo \"FAILED \$f\"; done; fi") # casks are macOS-only
[ ${#pipx[@]} -eq 0 ] || cmd+=("for f in ${pipx[*]}; do pipx install \"\$f\" || echo \"FAILED \$f\"; done")
# system ruby is too old for these gems: use Homebrew's when brew exists, installing into $DCR_USER_BIN (default ~/.local/bin, on review_checks.sh's PATH)
for p in ${gem[@]+"${gem[@]}"}; do cmd+=("\$(command -v brew >/dev/null && echo \$(brew --prefix ruby)/bin/)gem install $p${lb:+ -n $(q "$lb")} || echo FAILED ${p%% *}"); done
for i in ${!oth[@]}; do cmd+=("${oth[i]} || echo FAILED ${othb[i]}"); done
[ ${#fix[@]} -eq 0 ] || cmd+=("${fix[@]}")
[ ${#cmd[@]} -gt 0 ] || { if [ "$lin" = 1 ] && [ "$miss" -gt 0 ]; then echo "# nothing this line can install: the listing names what is missing"; else echo "# nothing to provision"; fi >&3; exit 0; }
cmd+=("bash $(q "$self")") # re-check at the end so the owner sees what is still missing
line=; for c in "${cmd[@]}"; do line+="${line:+; }$c"; done
printf '%s\n' "$line" >&3
