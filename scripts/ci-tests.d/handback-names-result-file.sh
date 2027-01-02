# A test claim that handback accepts is reported with the result file that backs it.
set +e  # the runner starts a ci-tests.d file with bash -e; the cases below read $? themselves
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/perun-handback-names-result-file.XXXXXX")" || exit 1
trap 'find "$WORK" -depth -delete' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE PERUN_RUN_DIR
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CEILING_DIRECTORIES="$WORK" PERUN_HEAVY_DIR="$WORK/hv/heavy"
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }
export XDG_CACHE_HOME="$WORK/cache" HOME="$WORK/home"; mkdir -p "$HOME"
git init -q "$WORK/r"; git -C "$WORK/r" -c user.email=t@example.com -c user.name=T commit -q --allow-empty -m base
printf 'run-ci-tests --affected: 1/1 pass\n' >"$WORK/claim.md"; echo 'lint ok' >"$WORK/plain.md"
mkdir -p "$WORK/r/.git/perun"
tree="$(git -C "$WORK/r" rev-parse 'HEAD^{tree}')"
printf '{"kind":"affected","tree":"%s","suites":{"a.sh":0},"base":"x","utc":"u","rc":0}' "$tree" >"$WORK/r/.git/perun/$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import lkg; print(lkg.affected_name(sys.argv[2], sys.argv[3]))' "$SC" "$tree" "$WORK/r")"
gaps() { python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import handback; r = handback.test_claim_gaps(sys.argv[2], "HEAD", sys.argv[3], "HEAD"); print("gaps", r)' "$SC" "$1" "$WORK/r"; }
out="$(gaps "$WORK/claim.md")"; grep -q '^test claim L1 backed: .*result file .*.*affected\.json' <<<"$out" && grep -qx 'gaps (\[\], \[\])' <<<"$out"; ok $? "an accepted claim names the result file"
out="$(gaps "$WORK/plain.md")"; ! grep -q backed <<<"$out"; ok $? "control: no claim, nothing printed"
echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
