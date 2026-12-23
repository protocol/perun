#!/usr/bin/env bash
# supply_chain_check.sh OSV API fallback: every pin is queried or the line or file is named as not checked, and a partial
# result never prints the clean message. osv-scanner and curl are stubbed: no network.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SC="${SUPPLY_CHAIN_SC:-$ROOT/.claude/skills/deep-code-review/scripts/supply_chain_check.sh}"
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-osvpart.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'rm -rf "$T"' EXIT
fail=0
mkdir -p "$T/bin"
printf '#!/usr/bin/env bash\nexit 2\n' >"$T/bin/osv-scanner"
# fake curl: querybatch marks three exact name/version pairs vulnerable; vulns/ID returns a high advisory
cat >"$T/bin/curl" <<'S'
#!/usr/bin/env bash
case "$*" in
  *querybatch*) python3 -c 'import json,sys
bad={("django","2.2.0"),("jinja2","2.10"),("lodash","4.17.15")}
q=json.loads(sys.argv[1])["queries"]
print(json.dumps({"results":[{"vulns":[{"id":"GHSA-fake"}]} if (x["package"]["name"],x["version"]) in bad else {} for x in q]}))' "${@: -1}" ;;
  *) echo '{"id":"GHSA-fake","database_specific":{"severity":"HIGH"}}' ;;
esac
S
chmod +x "$T/bin"/*
run() { (PATH="$T/bin:$PATH" bash "$SC" --online "$@" 2>&1) && echo "RC=0" || echo "RC=$?"; }
has() { if printf '%s\n' "$2" | grep -qF -- "$3"; then echo "ok   $1"; else printf 'FAIL %s (missing: %s)\n%s\n' "$1" "$3" "$2"; fail=1; fi; }
hasnt() { if printf '%s\n' "$2" | grep -qF -- "$3"; then printf 'FAIL %s (present: %s)\n%s\n' "$1" "$3" "$2"; fail=1; else echo "ok   $1"; fi; }
LOCK3='{"lockfileVersion":3,"packages":{"node_modules/is-number":{"version":"7.0.0"}}}'

# every pin is read: extras, spaces around ==, markers, hash continuations, the old npm layout, an npm alias
mkdir -p "$T/found/v1" "$T/found/alias"
printf 'django[argon2]==2.2.0\njinja2 == 2.10\n' >"$T/found/requirements.txt"
printf '%s' "$LOCK3" >"$T/found/package-lock.json"
printf '{"lockfileVersion":1,"dependencies":{"a":{"version":"1.0.0","dependencies":{"lodash":{"version":"4.17.15"}}}}}' >"$T/found/v1/package-lock.json"
o=$(run "$T/found")
has "extras pin is queried" "$o" "django@2.2.0"
has "spaced pin is queried" "$o" "jinja2@2.10"
has "old npm layout is queried, nested too" "$o" "lodash@4.17.15"
hasnt "all read: no partial line" "$o" "partial coverage"
has "findings still fail" "$o" "RC=1"
printf '{"lockfileVersion":3,"packages":{"node_modules/shim":{"name":"lodash","version":"4.17.15"}}}' >"$T/found/alias/package-lock.json"
has "npm alias is queried by its real name" "$(run "$T/found/alias")" "lodash@4.17.15"
printf '{"lockfileVersion":1,"dependencies":{"shim":{"version":"npm:lodash@4.17.15"}}}' >"$T/found/alias/package-lock.json"
has "old-layout alias is queried by its real name" "$(run "$T/found/alias")" "lodash@4.17.15"

# what is not read is named, and the clean message is not printed
P="$T/partial"; mkdir -p "$P/old"
printf 'requests>=2.0\n-r other.txt\n-e .\nflask==2.*\n' >"$P/requirements.txt"
printf 'urllib3\n' >"$P/other.txt"
printf '%s' "$LOCK3" >"$P/package-lock.json"
printf '{"lockfileVersion":1,"dependencies":{"thing":{"version":"git+https://example.com/acme/thing.git"}}}' >"$P/old/package-lock.json"
printf '[[package]]\nname="jinja2"\nversion="2.10"\n' >"$P/uv.lock"
printf '{"lockfileVersion":1,"packages":{"lodash":["lodash@4.17.15","",{},"x"]}}' >"$P/bun.lock"
o=$(run "$P")
for w in 'requirements.txt:1' 'requirements.txt:2' 'requirements.txt:3' 'requirements.txt:4' 'old/package-lock.json (thing)' 'uv.lock' 'bun.lock'; do
  has "partial: $w named" "$o" "$w not checked"
done
hasnt "partial: clean message not printed" "$o" "no advisories"
has "partial: says partial" "$o" "osv-scanner: partial result"
has "partial: exit 1" "$o" "RC=1"
o=$(run --allow-skip "$P")
has "partial with --allow-skip: exit 0" "$o" "RC=0"
has "partial with --allow-skip: still named" "$o" "uv.lock not checked"
hasnt "partial with --allow-skip: clean message not printed" "$o" "no advisories"

# nothing readable at all stays a failure, and the reason is named
mkdir -p "$T/none"; printf 'requests>=2.0\n' >"$T/none/requirements.txt"
o=$(run --allow-skip "$T/none")
has "nothing readable: still a failure" "$o" "FAIL osv-scanner: exit 2"
has "nothing readable: line named" "$o" "requirements.txt:1 not checked"

# line continuation as pip reads it: a comment line ends the join, and a backslash on the last line drops nothing
mkdir -p "$T/cont/comment" "$T/cont/last"
printf 'flask==1.0\n# pinned for now \\\ndjango==2.2.0\n' >"$T/cont/comment/requirements.txt"
printf 'flask==1.0\ndjango==2.2.0 \\\n' >"$T/cont/last/requirements.txt"
for w in comment last; do
  o=$(run --allow-skip "$T/cont/$w")
  has "backslash ($w): pin is still queried" "$o" "django@2.2.0"
  has "backslash ($w): finding still fails" "$o" "RC=1"
done

# pip's requirements/ folder is read, and the two newer lockfile names are named
mkdir -p "$T/folder/requirements"; printf 'django==2.2.0\n' >"$T/folder/requirements/prod.txt"
: >"$T/folder/pylock.toml"; : >"$T/folder/deno.lock"
o=$(run "$T/folder")
has "requirements/ folder: pin is queried" "$o" "django@2.2.0"
has "pylock.toml named" "$o" "pylock.toml not checked"
has "deno.lock named" "$o" "deno.lock not checked"

# a long list is cut with a count
mkdir -p "$T/long"; printf 'next==1.0.0\n' >"$T/long/requirements.txt"
for i in $(seq 1 30); do echo "pkg$i"; done >>"$T/long/requirements.txt"
: >"$T/long/uv.lock"
o=$(run "$T/long")
has "long list: a lockfile is named before the lines are cut" "$o" "uv.lock not checked"
has "long list: count of the rest" "$o" "11 more not checked"

# a file that was read in full gives no partial line (and included requirement files are read, not reported)
C="$T/clean"; mkdir -p "$C/node_modules/x"
printf '# pinned\n--index-url https://example.com/simple\n--require-hashes\n-r requirements-dev.txt\n-c requirements-dev.txt\nflask==1.0 \\\n    --hash=sha256:aa \\\n    --hash=sha256:bb\n    # via app\nurllib3[socks] == 1.26.0 ; python_version < "4"  # note\nattrs==23.1.0 --hash=sha256:cc\n\n' >"$C/requirements.txt"
printf '\xef\xbb\xbfpytest==7.0.0\n' >"$C/requirements-dev.txt"
printf '{"lockfileVersion":3,"packages":{"":{},"packages/a":{"name":"a","version":"1.0.0"},"node_modules/a":{"resolved":"packages/a","link":true},"node_modules/is-number":{"version":"7.0.0"}}}' >"$C/package-lock.json"
printf 'x\n' >"$C/node_modules/x/uv.lock"
o=$(run --allow-skip "$C")
hasnt "fully pinned: no partial line" "$o" "partial coverage"
has "fully pinned: clean message" "$o" "osv-scanner: no advisories"
has "fully pinned: exit 0" "$o" "RC=0"
exit $fail
