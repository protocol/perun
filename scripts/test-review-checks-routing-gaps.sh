#!/usr/bin/env bash
# review_checks.sh routing gaps: Docker Compose files reach kics, trivy is asked for development dependencies (the rows keep
# their "(scope: dev)" tag), lockfiles such as uv.lock are named when nothing scanned them, and zizmor's self-hosted-runner
# audit is shown without the rest of its auditor persona. Every scanner is a stub on a hermetic PATH: nothing is installed or
# fetched. REVIEW_CHECKS=<path> runs another copy of the script (used to prove the cases fail before the change).
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/rgaps.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; chmod -R u+w "$T"; rm -r -- "$T"' EXIT
pass=0 total=0
chk() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }
export PERUN_HEAVY_DIR="$T/heavy" DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN= REVIEW_OFFLINE=1 KLOG="$T/kics.log" TLOG="$T/trivy.log"
unset REVIEW_OSV REVIEW_OSV_DB_DIR REVIEW_TRIVY_CACHE OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY
mkdir -p "$T/repo" "$T/bin" "$T/sys" && cd "$T/repo" || exit 1
git init -q . && case "$(git rev-parse --show-toplevel)" in "$(cd "$T" && pwd -P)"/*) ;; *) echo "refusing: repo not under temp dir" >&2; exit 1 ;; esac
G() { git -c user.email=t@example.com -c user.name=t "$@"; }
G commit -q --allow-empty -m base && git branch base
for b in bash sh env git grep sed head tail cat rm mkdir mktemp dirname basename python3 perl timeout gtimeout jq true sort uniq paste tr cut wc awk date cp mv ls find touch tee readlink sleep comm xargs getconf; do
  p=$(type -P "$b") || continue; ln -s "$p" "$T/sys/$b" # only the system binaries review_checks.sh needs, never the host PATH
done
stub() { printf '#!/usr/bin/env bash\n%s\n' "$2" >"$T/bin/$1"; chmod +x "$T/bin/$1"; }
# kics logs the comma list it is given to scan
stub kics 'while [ $# -gt 0 ]; do [ "$1" != -p ] || printf "%s\n" "$2" | tr , "\n" >>"$KLOG"; shift; done'
# zizmor: an ordinary row, and (only under the auditor persona) the self-hosted runner row plus two more auditor/pedantic rows
stub zizmor 'row() { printf "{\"ident\":\"%s\",\"desc\":\"d\",\"determinations\":{\"persona\":\"%s\"},\"locations\":[{\"symbolic\":{\"key\":{\"Local\":{\"verbatim_path\":\"./.github/workflows/ci.yml\"}}},\"concrete\":{\"location\":{\"start_point\":{\"row\":%s}}}}]}" "$1" "$2" "$3"; }
a=; case " $* " in *" --persona=auditor "*) a=,$(row self-hosted-runner Auditor 3),$(row secrets-outside-env Auditor 4),$(row anonymous-definition Pedantic 5) ;; esac
printf "[%s%s]" "$(row template-injection Regular 6)" "$a"; exit 13'
# trivy reports the development package only when it is asked to; TRIVY_OLD=1 is a release without the flag
stub trivy 'echo "$*" >>"$TLOG"
case " $* " in
  *" --help "*) [ -n "${TRIVY_OLD:-}" ] || echo "      --include-dev-deps   include development dependencies" ;;
  *" --include-dev-deps "*) echo "{\"Results\":[{\"Target\":\"package-lock.json\",\"Vulnerabilities\":[{\"VulnerabilityID\":\"CVE-T\",\"PkgName\":\"acme-dev\",\"InstalledVersion\":\"1.0.0\",\"Severity\":\"HIGH\",\"Title\":\"t\"}]}]}" ;;
  *) echo "{\"Results\":[{\"Target\":\"package-lock.json\"}]}" ;;
esac'

mkdir -p .github/workflows config deploy
printf 'services:\n  app:\n    image: acme/app:1\n' >compose.yml
cp compose.yml deploy/docker-compose.prod.yaml; cp compose.yml deploy/compose-dev.yml
cp compose.yml config/composer.yml; cp compose.yml config/app.yml
printf 'on: pull_request\njobs:\n  t:\n    runs-on: self-hosted\n    steps:\n      - run: "true"\n' >.github/workflows/ci.yml
printf '{"name":"d","lockfileVersion":3,"packages":{"":{"name":"d","devDependencies":{"acme-dev":"1.0.0"}},"node_modules/acme-dev":{"version":"1.0.0","dev":true}}}\n' >package-lock.json
others=(uv.lock pdm.lock Pipfile.lock Gemfile.lock bun.lock packages.lock.json gradle.lockfile mix.lock pubspec.lock npm-shrinkwrap.json)
for f in "${others[@]}"; do echo '{}' >"$f"; done
G add . && G commit -q -m files

run() { PATH="$T/bin:$T/sys" bash "$RC" --base base 2>"$T/err" >"$T/out" || { cat "$T/err" >&2; exit 1; }; }
run
has() { jq -e "$1" "$T/out" >/dev/null; }

[ "$(grep -c -E '^(\./)?(compose\.yml|deploy/docker-compose\.prod\.yaml|deploy/compose-dev\.yml)$' "$KLOG")" = 3 ]; chk $? "compose files reach kics"
! grep -q 'config/' "$KLOG"; chk $? "other YAML without a header line still does not reach kics"
has 'any(.[]; .tool=="trivy" and .rule=="CVE-T" and (.message | endswith("(scope: dev)")))'; chk $? "a development dependency gets a trivy row tagged dev"
miss=; for f in "${others[@]}"; do has "any(.[]; .tool==\"dep-scan\" and .file==\"$f\" and .rule==\"not-checked\")" || miss+=" $f"; done
[ -z "$miss" ]; chk $? "a lockfile nothing scanned is named${miss:+:$miss}"
has 'any(.[]; .tool=="dep-scan" and .file=="npm-shrinkwrap.json" and (.message | contains("npm audit skipped")))'; chk $? "npm-shrinkwrap.json falls back to npm audit"
has '[.[] | select(.tool=="zizmor") | .rule] | sort == ["self-hosted-runner","template-injection"]'; chk $? "zizmor adds the self-hosted runner row and no other auditor row"

export TRIVY_OLD=1; : >"$TLOG"; run; unset TRIVY_OLD
! grep -v -- '--help' "$TLOG" | grep -q -- '--include-dev-deps' && grep -q -- '--scanners vuln' "$TLOG"; chk $? "a trivy without the flag still scans, without it"

echo "Tests: $pass/$total"
[ "$pass" = "$total" ]
