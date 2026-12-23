#!/usr/bin/env bash
# review_checks.sh in diff mode also scans the commits BASE..HEAD with gitleaks: a finding there is a gitleaks-history row plus
# a secret-exposure row. The first cases use a stub gitleaks (it reads the
# commit range it is given) and always run; the last ones use the real gitleaks when installed, else SKIP. Keys are made up
# and put together at run time. REVIEW_CHECKS=<path> runs another copy of the script.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
REAL=$(command -v gitleaks || true)
T=$(mktemp -d "${TMPDIR:-/tmp}/bsec.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; find "$T" -depth -delete' EXIT
unset REVIEW_OSV REVIEW_OSV_DB_DIR OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY REVIEW_SEMGREP_CONFIG REVIEW_OFFLINE REVIEW_TRIVY_CACHE REVIEW_FIXTURE_ROWS REVIEW_TEST_CMD REVIEW_HISTORY_MAX
export DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN= REVIEW_SEMGREP_REGISTRY=0 PERUN_HEAVY_DIR="$T/heavy" REVIEW_LEASE_WAIT=0
n=0 fail=0
t() { local d=$1; shift; n=$((n + 1)); if "$@" >/dev/null 2>&1; then echo "ok - $d"; else echo "FAIL - $d"; fail=$((fail + 1)); fi; }
not() { ! "$@"; }
G() { git -c user.email=t@example.com -c user.name=t "$@"; }
mkdir -p "$T/sys" "$T/stub" "$T/real"
for b in bash env git grep sed head tail cat rm mkdir mktemp dirname basename python3 perl timeout gtimeout jq true sort uniq paste tr cut wc awk date cp mv ls find touch tee readlink sleep cmp nice uname tar xargs; do
  p=$(type -P "$b") || continue; ln -s "$p" "$T/sys/$b"
done
cat >"$T/stub/gitleaks" <<'EOF'
#!/usr/bin/env python3
import json, os, re, subprocess, sys
a = sys.argv[1:]
if a[:1] == ["version"]:
    print("8.30.1")
    sys.exit(0)
if "-r" in a:
    found, sha, path, num = [], "", "", 0
    def add(line, path, num, sha):
        secret = line[line.index("FAKEKEY"):]
        found.append({"File": path, "StartLine": num, "RuleID": "stub-key", "Description": "stub key", "Secret": secret, "Match": secret, "Commit": sha, "Fingerprint": sha + ":" + path, "Date": "2026-01-01T00:00:00Z"})
    if "--no-git" in a:
        src = a[a.index("-s") + 1]
        for p in [src] if os.path.isfile(src) else [os.path.join(d, f) for d, dirs, names in os.walk(src) if ".git" not in d for f in names]:
            for i, line in enumerate(open(p, errors="replace").read().splitlines(), 1):
                if "FAKEKEY" in line: add(line, os.path.normpath(p), i, "")
    elif "--log-opts" in a:
        log = subprocess.run(["git", "log", "-p", "--format=commit %H", *a[a.index("--log-opts") + 1].split()], capture_output=True, text=True).stdout
        for line in log.splitlines():
            if line.startswith("commit "): sha = line[7:]
            elif line.startswith("+++ b/"): path = line[6:]
            elif line.startswith("@@"): num = int(re.search(r"\+(\d+)", line)[1])
            elif line.startswith(("+", " ")):
                if line.startswith("+") and "FAKEKEY" in line: add(line, path, num, sha)
                num += 1
    with open(a[a.index("-r") + 1], "w") as f:
        json.dump(found, f)
EOF
chmod +x "$T/stub/gitleaks"
printf '#!/bin/sh\necho called >>%q\necho PRIVATE\n' "$T/gh.log" >"$T/stub/gh"; chmod +x "$T/stub/gh"
newrepo() { # newrepo NAME: fresh repo under $T, cwd inside it, one commit, branch base on it
  mkdir -p "$T/$1" && cd "$T/$1" && git init -q . && case "$(git rev-parse --show-toplevel)" in "$(cd "$T" && pwd -P)"/*) ;; *) echo "refusing: repo not under temp dir" >&2; exit 1 ;; esac
  echo x >a.txt; commit; git branch -f base
}
commit() { G add -A && G commit -q --allow-empty -m change; }
two_commits() { printf 'key = %s\n' "$1" >conf.txt; commit; git rm -q conf.txt; commit; }
one_kept_one_removed() { # $1 stays on line 1; $2 is added on line 9 and removed by the next commit
  printf 'a = %s\n' "$1" >conf.txt; commit
  printf '\n\n\n\n\n\n\nb = %s\n' "$2" >>conf.txt; commit
  printf 'a = %s\n' "$1" >conf.txt; commit
}
run() { PATH="$PREFIX:$T/sys" bash "$RC" --base base "$@" >"$T/out" 2>"$T/err" || true; }
rows() { jq -e --argjson n "$1" "[.[] | select($2)] | length == \$n" "$T/out"; } # rows COUNT JQ_FILTER
has() { jq -e "any(.[]; $1)" "$T/out"; }
HIST='.tool=="gitleaks-history" and .rule!="not-checked"'
EXPO='.tool=="secret-exposure" and (.rule | startswith("exposure-p"))'
KEY=FAKE$(printf KEY)-$((RANDOM + 100000))

PREFIX=$T/stub
newrepo gone; two_commits "$KEY"; run
t "branch commits: a gitleaks-history row" rows 1 "$HIST and .file==\"conf.txt\""
t "branch commits: counted as introduced by the diff" has "$HIST and .new==true"
t "branch commits: a secret-exposure row" has "$EXPO"
t "branch commits: the value is not printed" not grep -q "$KEY" "$T/out" "$T/err"
: >"$T/gh.log"; REVIEW_OFFLINE=1 run
t "offline: the row is still reported" rows 1 "$HIST"
t "offline: repository visibility is not looked up" not test -s "$T/gh.log"
t "offline: says so" grep -q 'visibility not looked up' "$T/err"

newrepo clean; echo 'x = 1' >a.py; commit; run
t "clean branch: no gitleaks-history row" rows 0 "$HIST"

newrepo onbase; two_commits "$KEY"; git branch -f base; echo y >>a.txt; commit; run
t "only in a commit that base already has: no row" rows 0 "$HIST"

newrepo two; one_kept_one_removed "$KEY" "$KEY-b"; run
t "two keys: the file scan reports the kept one" rows 1 '.tool=="gitleaks" and .file=="conf.txt" and .line==1'
t "two keys: the removed one has its history row" rows 1 "$HIST and .line==9"
t "two keys: the kept one is not listed again from history" rows 0 "$HIST and .line==1"

PREFIX=$T/real # no gitleaks on this PATH
newrepo nogl; two_commits "$KEY"; run
t "gitleaks missing: a not-checked row says secrets were not scanned" has '.tool=="gitleaks" and .rule=="not-checked"'

if [ -n "$REAL" ]; then
  ln -s "$REAL" "$T/real/gitleaks"
  PK=$(printf 'gh%s_%s' p "$(python3 -c 'import random,string;print("".join(random.choice(string.ascii_letters+string.digits) for _ in range(36)))')")
  newrepo realgone; two_commits "\"$PK\""; run
  t "real gitleaks: a key in the branch commits gives a gitleaks-history row" has "$HIST"
  t "real gitleaks: and exposure-p0" has '.tool=="secret-exposure" and .rule=="exposure-p0"'
  t "real gitleaks: the value is not printed" not grep -q "$PK" "$T/out" "$T/err"

  newrepo realkept; printf 'key = "%s"\n' "$PK" >conf.txt; commit; run
  t "real gitleaks: a key still in the file is reported once by the file scan" rows 1 '.tool=="gitleaks" and .file=="conf.txt"'
  t "real gitleaks: and not a second time from history" rows 0 "$HIST"

  PK2=$(printf 'gh%s_%s' p "$(python3 -c 'import random,string;print("".join(random.choice(string.ascii_letters+string.digits) for _ in range(36)))')")
  newrepo realtwo; one_kept_one_removed "\"$PK\"" "\"$PK2\""; run
  t "real gitleaks: two keys, the removed one has its history row" rows 1 "$HIST and .line==9"
  t "real gitleaks: two keys, the kept one is listed once" rows 1 '.file=="conf.txt" and .line==1 and (.tool | startswith("gitleaks"))'

  newrepo accepted; echo 'conf.txt:github-pat:1' >.gitleaksignore; commit; git branch -f base; printf 'key = "%s"\n' "$PK" >conf.txt; commit; run
  t "real gitleaks: a fingerprint accepted on base gives no row from history either" rows 0 '.file=="conf.txt"'

  newrepo selfadded; echo 'conf.txt:github-pat:1' >.gitleaksignore; printf 'key = "%s"\n' "$PK" >conf.txt; commit; git rm -q conf.txt; commit; run
  t "real gitleaks: a fingerprint that the change itself adds does not hide the history row" has "$HIST"

  newrepo realclean; echo 'x = 1' >a.py; commit; run
  t "real gitleaks: clean branch, no secret row" rows 0 '.tool | test("gitleaks|secret-exposure")'
else
  echo "SKIP - gitleaks not installed: real gitleaks cases"
fi

echo "$((n - fail)) / $n passed"
[ "$fail" = 0 ]
