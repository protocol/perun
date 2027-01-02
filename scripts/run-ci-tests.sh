#!/usr/bin/env bash
# run-ci-tests.sh — local full ci-tests suite (every scripts/ci-tests.d/*.sh, as the CI "Per-PR tests" step runs them).
# Also runs the privacy gate and the trigger lint (CI's "Prose lessons carry a mechanism") before the tests.
# A red test does not stop the run: it is reported at once, the rest still run, and the last lines name every red one.
# A test that could not run (exit 126/127, or no space left on device) is listed as COULD NOT RUN; exit 69 when no test failed otherwise.
# Exit 0 only when all pass; then records the last-known-good pointer (lkg.py record, HEAD). A failure records nothing.
# PERUN_TEST_TIMEOUT_S: wall-clock seconds each test may run (default 900; a missing, non-numeric or non-positive value means 900). A test past it
#   is killed and fails with "run-ci-tests: FAIL <test> (timed out after <secs>s)", like any other failure (a receipt records its rc, 142).
# Each test also gets a soft process limit (the user's processes now + 800, never raised; PERUN_TEST_NPROC_EXTRA changes the 800).
# --affected [BASE]: run only the tests a changed file can reach. BASE = the argument, else RUN_CI_BASE, else BASE_SHA (the pre-push
#   hook's resolved base), else merge-base with origin/main; none resolves: prints "affected: NOT RUN (no base)", exit 0 (never blocks a push).
#   changed = BASE vs the working tree plus untracked files (NUL-delimited, unquoted names; a path that is not a file, symlink or deleted
#   fails closed). A ci-tests.d test is selected when it, or a scripts/test-*.sh / test_*.py it invokes (one level), names a changed file
#   (whole-name match; SKILL.md, ci.yml, README.md, INDEX.md, CHANGELOG.md need the repo-relative path). A changed .sh/.py no test names
#   gets one reverse-dependency hop (scripts that source/import it); still none: "UNCOVERED: <file> (no test names it; CI only)".
#   scripts/test-ci-gates.sh is left to CI (sharded there) unless it or scripts/ci-gates.sh changed.
#   always= (below): whole-tree gates of CI's "cheap" job flag files no test names, so selection by name never reaches them; they run first on every
#   non-empty --affected run (when one is red, the others still run and the run stops before the suites, so a refused push stays fast), a changed one is not UNCOVERED, and each is in --list-affected and the receipt (a .py entry runs under python3).
#   More than PERUN_AFFECTED_MAX changed files (default 2000): matching them one by one grows with files (the 86,000 of one generated commit ran for hours), so nothing is matched; it says so,
#   selects every ci-tests.d test and scans the whole tree for privacy.
#   Whole-tree readers: a test not selected otherwise, whose text, or an invoked scripts/test-*.sh / test_*.py, matches tree_rx (a glob, walk, find or
#   git ls-files rooted at the repo) is selected on every non-empty run, as any changed file can break it; the slow ones in tree_ci are left to CI and named.
#   Privacy scans only the changed files (the whole tree when a .banlist*.txt, ci-gates.sh or secret_scan.py changed). Not the full
#   suite, so it never records the last-known-good pointer. It records a kind=affected receipt instead (lkg.record_affected_cli, no CLI subcommand: HEAD, the
#   working-tree tree hash taken before the suites run, base, each selected suite's rc, overall rc; a failure records too, with the suites
#   it skipped after a red whole-tree gate as "-"; the runner's own blob; none when the suites changed the tree), which handback.py --body-file checks a
#   "run-ci-tests/affected pass" claim against. No changed files: runs nothing, exit 0.
#   Before the suites it runs `scripts/regen-unlanded.sh` against the merge-base of HEAD and origin/main (origin/main when there is none):
#   CI rebuilds before any gate on its merge ref, whose VERSION is origin/main's, so a branch behind origin/main must compare at its merge-base
#   (lane PRs do not commit INDEX*.md, SHA256SUMS or size rows, so a new script is missing from a stale committed index); after them it
#   restores the derived files (land-release.sh's GENERATED) that rebuild changed to their pre-run bytes (an already-dirty one keeps its
#   edit, one it created is removed; one edited since the rebuild is kept, with a note; any other file is never touched), also on an early
#   exit or a TERM/INT (deferred until the rebuild ends, so it cannot write after the restore).
#   Selection, privacy and the receipt's tree hash use the tree as it was before the rebuild. No regen-unlanded.sh or no tree hash: no rebuild.
#   When it did not run every registered scripts/ci-tests.d entry, it says how many it left out and writes their names to
#   perun-left-out.txt in the git folder (the last line, or just above the red tests).
# --list-affected [BASE]: the dry form of --affected: prints "affected: N of M tests" and one "selected: <suite>" line per suite it would run,
#   then exits 0 without the privacy/trigger gates, any suite or any receipt (lkg.py affected-check re-derives the selection with it).
set -uo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || exit 1
affected=0 list=0 base="${RUN_CI_BASE:-}" arg=
case "${1:-}" in
  --affected) affected=1; arg="${2:-}" ;;
  --list-affected) affected=1 list=1; arg="${2:-}" ;;
  "") [ "$#" -eq 0 ] || { echo "run-ci-tests: nothing selected, stop: an empty argument is not a request for the whole suite" >&2; exit 2; } ;;
  *) echo "usage: run-ci-tests.sh [--affected [BASE] | --list-affected [BASE]]" >&2; exit 2 ;;
esac
[ "$affected" -eq 1 ] || [ -n "$base" ] || base="$(git merge-base HEAD origin/main 2>/dev/null)"
changed= full_privacy=0
if [ "$affected" -eq 1 ]; then
  [ -z "$arg" ] || git cat-file -e "$arg^{commit}" 2>/dev/null || { echo "run-ci-tests: FAIL --affected: BASE '$arg' is not a commit" >&2; exit 1; }
  base=; for c in "$arg" "${RUN_CI_BASE:-}" "${BASE_SHA:-}" "$(git merge-base HEAD origin/main 2>/dev/null)"; do
    if [ -n "$c" ] && git cat-file -e "$c^{commit}" 2>/dev/null; then base="$c"; break; fi
  done
  [ -n "$base" ] || { echo "affected: NOT RUN (no base)"; exit 0; }  # no base to diff against: never block a push
  chg="$(mktemp "${TMPDIR:-/tmp}/run-ci-tests.XXXXXX")" tsv="$(mktemp "${TMPDIR:-/tmp}/run-ci-tests.XXXXXX")" || exit 1
  regened=0 post=  # regened=1 from the moment the rebuild below starts; post = the tree it left (hashed here when a signal cut it short)
  unregen() {  # put back every derived file the rebuild changed ($tree → $post) whose bytes are still the rebuild's; idempotent
    local f cur gen; [ "$regened" -eq 1 ] || return 0; regened=0
    gen="$(sed -n "s/^GENERATED='\(.*\)'\$/\1/p" scripts/land-release.sh 2>/dev/null)"  # its one source, read as train_land.sh reads it
    [ -n "$gen" ] || { echo "run-ci-tests: rebuilt derived files not restored (no GENERATED in land-release.sh); check git status" >&2; return 0; }
    [ -n "$post" ] || post="$(python3 .claude/skills/agentic-delivery/scripts/lkg.py tree 2>/dev/null)" \
      || { echo "run-ci-tests: rebuilt derived files not restored (no tree hash); check git status" >&2; return 0; }
    git diff-tree -r --no-renames --name-only -z "$tree" "$post" | while IFS= read -r -d '' f; do
      [[ "$f" =~ ^($gen)$ ]] || continue  # not a rebuild output: any change to it in the window is someone else's, never reverted
      cur=; [ ! -e "$f" ] || cur="$(git hash-object -- "$f")"
      [ "$cur" = "$(git rev-parse -q --verify "$post:$f")" ] || { echo "run-ci-tests: kept $f (changed after the rebuild)" >&2; continue; }
      if git cat-file -e "$tree:$f" 2>/dev/null; then git show "$tree:$f" >"$f"; else rm -f -- "$f"; fi
    done
  }
  trap 'unregen; rm -f "$chg" "$tsv"' EXIT
  { git -c core.quotepath=false diff --no-renames --name-only -z "$base" && git -c core.quotepath=false ls-files -o --exclude-standard -z; } | LC_ALL=C sort -zu >"$chg" || { echo "run-ci-tests: FAIL --affected: cannot list changed files" >&2; exit 1; }
  many= max="${PERUN_AFFECTED_MAX:-}"; case "$max" in ''|*[!0-9]*|??????????*) max=2000 ;; *) max=$((10#$max)) ;; esac
  count="$(tr -cd '\0' <"$chg" | wc -c | tr -d ' ')"
  if [ "$count" -gt "$max" ]; then  # the per-file loop below and the selection both grow with this count
    echo "affected: $count changed files, more than $max (PERUN_AFFECTED_MAX): not matching them to tests; selecting every test"
    many=1 full_privacy=1
    changed="$(tr '\0' '\n' <"$chg" | grep -xE 'scripts/(test-)?ci-gates\.sh')"$'\n'
  fi
  pt=()  # changed regular files the privacy scan reads (the tree holds ~90k fixture files: a whole-tree scan takes minutes; CI still scans it all)
  while IFS= read -r -d '' f; do
    case "$f" in *$'\n'*|*$'\t'*) echo "run-ci-tests: FAIL --affected: refusing a changed path with a newline or tab: $f" >&2; exit 1 ;; esac
    case "$f" in .banlist*.txt|scripts/ci-gates.sh|scripts/secret_scan.py) full_privacy=1 ;; esac  # the privacy rules themselves changed
    if [ -L "$f" ] || [ ! -e "$f" ]; then :  # symlink, or deleted (still named: a test may reference it)
    elif [ -f "$f" ]; then pt+=("$f")
    else echo "run-ci-tests: FAIL --affected: changed path is neither file, symlink nor deleted: $f" >&2; exit 1; fi
    changed="$changed$f"$'\n'
  done < <([ -n "$many" ] || cat "$chg")
  [ -n "$changed" ] || { echo "affected: 0 of $(ls scripts/ci-tests.d/*.sh | wc -l | tr -d ' ') tests (no changed files vs $(git rev-parse --short "$base"); nothing to run)"; exit 0; }
fi
if [ "$list" -eq 0 ]; then  # (--list-affected is dry: no run dir, no gates)
  # PERUN_RUN_DIR (optional): this run's log dir; plain mkdir refuses a dir that already exists, so a rerun never overwrites an earlier run's evidence.
  [ -z "${PERUN_RUN_DIR:-}" ] || mkdir "$PERUN_RUN_DIR" || { echo "run-ci-tests: run dir $PERUN_RUN_DIR already exists; pick a fresh one" >&2; exit 1; }
  # The two cheap CI gates a push is most often rejected on, run first (a missing privacy input or an unresolvable base fails closed).
  echo "== privacy"
  [ -f scripts/ci-gates.sh ] && [ -f .banlist.txt ] || { echo "run-ci-tests: FAIL privacy: scripts/ci-gates.sh or .banlist.txt missing (fail closed)" >&2; exit 1; }
  if [ "$affected" -eq 0 ] || [ "$full_privacy" -eq 1 ]; then pt=(.); fi  # (--affected declared pt above)
  if [ "${#pt[@]}" -gt 0 ]; then
    bash scripts/ci-gates.sh privacy --banlist .banlist.txt -- "${pt[@]}" || { echo "run-ci-tests: FAIL privacy" >&2; exit 1; }
  fi
  gate=.claude/skills/deep-code-review/scripts/fix_class_gate.py
  if [ -f "$gate" ]; then
    echo "== trigger lint"
    [ -n "$base" ] || { echo "run-ci-tests: FAIL trigger lint: no base (no origin/main; set RUN_CI_BASE)" >&2; exit 1; }
    python3 "$gate" --base "$base" --head HEAD \
      --trigger-glob '.claude/skills/*/references/*.md' --trigger-glob '.claude/skills/*/SKILL.md' \
      --test-glob '.claude/skills/*/evals/evals.json' --test-glob '.claude/skills/*/scripts/*' \
      --test-glob 'scripts/test-ci-gates.sh' --test-glob 'scripts/test-*.sh' --test-glob 'scripts/test_*.py' \
      || { echo "run-ci-tests: FAIL trigger lint" >&2; exit 1; }
  fi
fi
sel='scripts/ci-tests.d/*.sh'  # unquoted below: the glob expands (full suite); --affected replaces it with the picked paths
if [ "$affected" -eq 1 ]; then
  esc() { printf '%s' "$1" | sed -E 's/[].[\\(){}*+?^$|]/\\&/g'; }
  rx() { printf '(^|[^A-Za-z0-9_.-])%s($|[^A-Za-z0-9_.-])' "$(esc "$1")"; }  # whole-name match: no name character on either side
  # match.py TSV GATES TEST...: for each TEST, "T<TAB>test<TAB>first label" (empty when none) over its text and the scripts/test-* it invokes; then
  # "H<TAB>label" for every label that matched. A "label<TAB>name" row matches where name stands whole (no name character on either side). One
  # process for all tests: a grep per test with one pattern per changed file took longer than any timeout at a few hundred files.
  match_py='import os, re, sys
def read(p): return open(p, encoding="latin-1", newline="\n").read()  # a CR in a file name is not a line end
rows = [r.split("\t", 1) for r in read(sys.argv[1]).split("\n") if r]
whole = [(l, n, re.compile("(?<![A-Za-z0-9_.-])" + re.escape(n) + "(?![A-Za-z0-9_.-])")) for l, n in rows]
out, hit = [], {}
for t in sys.argv[3:]:
    body = read(t)
    inv = set(re.findall(r"scripts/test[-_][A-Za-z0-9._-]+\.(?:sh|py)", body))
    texts = [body] + [read(i) for i in sorted(inv) if i != sys.argv[2] and os.path.isfile(i)]
    labs = [l for l, n, rx in whole if any(n in x and rx.search(x) for x in texts)]
    hit.update(dict.fromkeys(labs))
    out.append("T\t%s\t%s" % (t, labs[0] if labs else ""))
out += ["H\t" + l for l in hit]
sys.stdout.buffer.write("".join(o + "\n" for o in out).encode("latin-1"))'
  # pick TSV SELF: select each test match.py gives a label (SELF=1: a changed test selects itself); sets nhit = tests matched; appends the
  # matched labels to hitl. A matcher that fails ends the run: it must not read as "no test affected".
  pick() {
    local k t lab found; nhit=0
    found="$(python3 -I -c "$match_py" "$1" "$gates" $tests)" || { echo "run-ci-tests: FAIL --affected: cannot match changed files to tests" >&2; exit 1; }
    while IFS=$'\t' read -r k t lab; do
      if [ "$k" = H ]; then hitl="$hitl$t"$'\n'; continue; fi
      if [ "$2" = 1 ]; then case $'\n'"$changed" in *$'\n'"$t"$'\n'*) lab="$t"; hitl="$hitl${t##*/}"$'\n' ;; esac; fi
      [ -n "$lab" ] || continue
      nhit=$((nhit + 1))
      case " $sel " in *" $t "*) ;; *) sel="$sel $t" why_all="$why_all  ${lab}→${t}"$'\n' ;; esac
    done <<<"$found"
  }
  tests= total=0 gates=scripts/test-ci-gates.sh sel= why_all= hitl= unc=
  for t in scripts/ci-tests.d/*.sh; do if [ -f "$t" ]; then tests="$tests $t"; total=$((total + 1)); fi; done
  if [ -f "$gates" ]; then  # CI runs it sharded and its text names nearly every file: only a change to it or to ci-gates.sh selects it
    g="$(grep -xE 'scripts/(test-)?ci-gates\.sh' <<<"$changed" | head -1)"
    if [ -n "$g" ]; then sel=" $gates" total=$((total + 1)) why_all="  ${g##*/}→${gates}"$'\n' hitl="ci-gates.sh"$'\n'"test-ci-gates.sh"$'\n'; else echo "test-ci-gates: left to CI"; fi
  fi
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    n="${f##*/}"; case "$n" in SKILL.md|ci.yml|README.md|INDEX.md|CHANGELOG.md) n="$f" ;; esac  # ubiquitous basenames: require the repo-relative path
    printf '%s\t%s\n' "$n" "$n"
  done <<<"$changed" >"$tsv"
  if [ -n "$many" ]; then sel="$sel$tests"; else pick "$tsv" 1; fi
  # Gates CI's "cheap" job runs on every PR over the whole tree, so no test names the file one of them flags (a line ending in a bare mktemp in
  # comms_lint.py failed CI after a 59/59 affected pass). Seconds each, need no regenerated file; the scripts/ci-tests.d entries are repo-invariant tests (<=1 s) that were the 5 selector misses of a replay of recent per-PR CI failures (10 sampled escapes, 6 resolved; skill_index.py --check does: left to CI).
  always='scripts/test-mktemp-tmpdir.sh scripts/check_section_pointers.py .claude/skills/deep-code-review/scripts/derived_numbers.py scripts/ci-tests.d/tests-wired.sh scripts/ci-tests.d/skill-index-split.sh scripts/ci-tests.d/review-appsec-split.sh scripts/ci-tests.d/perpr-shard-balance.sh scripts/ci-tests.d/wave-ak-mechanisms.sh'
  al=
  for t in $always; do
    [ -f "$t" ] || continue  # absent (a fixture repo): skipped
    case " $sel " in *" $t "*) ;; *) why_all="$why_all  always→${t}"$'\n' ;; esac  # already selected by name: that reason is the one printed
    al="$al $t"
    case "$t" in  # a ci-tests.d entry is already in total, and may be selected by name too: run it once, in the always slot
      scripts/ci-tests.d/*) sel=" $(printf '%s\n' $sel | grep -vxF "$t" | tr '\n' ' ')" ;;
      *) total=$((total + 1)) ;;
    esac
    hitl="$hitl${t##*/}"$'\n'
  done
  sel="$al$sel"  # first: seconds each; a red one keeps the suites from starting
  # one reverse-dependency hop for a changed script no test names: scripts that source/import it, then the tests naming those
  while IFS= read -r f; do
    case "$f" in *.sh|*.py) ;; *) continue ;; esac
    n="${f##*/}"; stem="${n%.*}"
    if grep -qxF "$n" <<<"$hitl"; then continue; fi
    deps="$(LC_ALL=C grep -lsE -e "$(rx "$n")" -e "^[[:space:]]*(import|from)[[:space:]]+$(esc "$stem")([^A-Za-z0-9_]|\$)" -- scripts/*.sh scripts/*.py .claude/skills/*/scripts/*.sh .claude/skills/*/scripts/*.py | grep -vxF "$f")"
    nhit=0
    if [ -n "$deps" ]; then
      while IFS= read -r d; do printf '%s\t%s\n' "${n}→${d##*/}" "${d##*/}"; done <<<"$deps" >"$tsv"
      pick "$tsv" 0
    fi
    [ "$nhit" -gt 0 ] || unc="${unc}UNCOVERED: $f (no test names it; CI only)"$'\n'
  done < <([ -n "$many" ] || printf '%s' "$changed")
  # Whole-tree readers (header). tree_ci: the two slowest (over 60 s each, or needs the network), left to CI.
  tree_rx='\b(SKILLS|SCRIPTS)\.r?glob\(|(ROOT|REPO)\b[^#=]*\.r?glob\(|\b(ROOT|REPO)\.r?glob\(|os\.walk\((ROOT|REPO)\b|"ls-files"[^#]*cwd=(str\()?(ROOT|REPO)\b|git +(-C +"?\$\{?(ROOT|REPO)\}?"? +)(ls-files|grep)\b|\bfind +"?\$\{?(ROOT|REPO)\}?|"?\$\{?(ROOT|REPO)\}?"?/[A-Za-z0-9_./-]*\*|glob\.glob\(f?"(scripts|\.claude|\.github|docs)\b|"git", "grep"|, *str\((ROOT|REPO)\)\]|ci-gates\.sh"? +(routing|enumeration|size|version)[^|;]* (\.|"\$ROOT")( |\)|$)'
  tree_ci='scripts/ci-tests.d/conflict-free-prs.bg.sh scripts/ci-tests.d/standards-coverage.sh'
  # two greps for all of them (not one set per test): the files that match, then the tests that are or invoke one
  read_tree="$(LC_ALL=C grep -lsE -e "$tree_rx" -- $tests scripts/test[-_]*.sh scripts/test[-_]*.py | grep -vxF "$gates")"
  for t in $( { grep '^scripts/ci-tests\.d/' <<<"$read_tree"; LC_ALL=C grep -lF -f <(grep -v -e '^$' -e '^scripts/ci-tests\.d/' <<<"$read_tree") -- $tests; } | sort -u); do
    case " $sel " in *" $t "*) continue ;; esac
    case " $tree_ci " in *" $t "*) unc="${unc}LEFT TO CI: $t (reads the whole tree; slow)"$'\n'; continue ;; esac
    sel="$sel $t" why_all="$why_all  whole-tree→${t}"$'\n'
  done
  echo "affected: $(echo $sel | wc -w | tr -d ' ') of $total tests (selected by: file→test) since $(git rev-parse --short "$base")"
  printf '%s%s' "$why_all" "$unc"
  if [ "$list" -eq 1 ]; then for t in $sel; do echo "selected: $t"; done; exit 0; fi
  tree="$(python3 .claude/skills/agentic-delivery/scripts/lkg.py tree 2>/dev/null)" || tree=  # the scanned state, before any suite can touch the tree
  if [ -f scripts/regen-unlanded.sh ] && [ -n "$tree" ]; then  # rebuild derived files as CI does (ci.yml: regen-unlanded.sh on the merge ref)
    rb="$(git merge-base HEAD origin/main 2>/dev/null)" || rb=origin/main  # a land on origin/main after the branch point must not read as "landed"
    trap 'exit 143' TERM; trap 'exit 130' INT  # deferred until the rebuild exits, then the EXIT trap restores
    regened=1; bash scripts/regen-unlanded.sh "$rb" || { echo "run-ci-tests: FAIL regen-unlanded.sh $rb (derived files)" >&2; exit 1; }
    post="$(python3 .claude/skills/agentic-delivery/scripts/lkg.py tree 2>/dev/null)" || { echo "run-ci-tests: FAIL --affected: cannot hash the rebuilt tree" >&2; exit 1; }
    trap - TERM INT
  fi
  res=(); for t in $sel; do res+=("$t=-"); done  # "-" = selected, not run (a whole-tree gate was red)
fi
# Wall-clock bound per test: PERUN_TEST_TIMEOUT_S seconds, 1 to 9 digits and positive, else 900 (`alarm 0` would mean no bound). Exit 142 = 128 + SIGALRM.
# perl is on stock macOS and the CI image; `or exit 127` keeps a failed exec a failure (as tbox in review_checks.sh), never a silent 0.
# The alarm sits inside the env scrubber so it lands on the test itself: perl wrapped around scrub_env.sh kills only the scrubber's shell and leaves the test running.
# The test runs as a child in its own process group (setpgrp, set from both sides) with its stdin off the tty and its own alarm armed (a test that reads the tty would stop,
# and a stopped process never acts on SIGALRM, so the parent arms the same alarm too). On the alarm or on INT/TERM/HUP/QUIT the parent sends the group TERM (+CONT), then KILL
# after 1 s; a signal is then re-raised so the runner sees death-by-signal, a timeout exits 142. After any exit the group gets KILL: a grandchild left holding our stdout
# open must not hang a piped caller. A test that arms its own alarm replaces the child's alarm, not the parent's.
secs="${PERUN_TEST_TIMEOUT_S:-}"
case "$secs" in ''|*[!0-9]*|??????????*) secs=900 ;; *) secs=$((10#$secs)); [ "$secs" -gt 0 ] || secs=900 ;; esac
bound=(perl -e '$s = shift; $p = fork // exit 127;
  $p or do { setpgrp 0, 0; open STDIN, "<", "/dev/null" if -t STDIN; alarm $s; exec @ARGV or exit 127 };
  setpgrp $p, $p; sub k { kill "TERM", -$p; kill "CONT", -$p; select undef, undef, undef, 1; kill "KILL", -$p }
  for $g (qw(INT TERM HUP QUIT)) { $SIG{$g} = sub { k(); $SIG{$_[0]} = "DEFAULT"; kill $_[0], $$ } }
  $SIG{ALRM} = sub { k(); exit 142 }; alarm $s; waitpid $p, 0; $r = $?; kill "KILL", -$p;
  exit(($r & 127) ? 128 + ($r & 127) : $r >> 8)' "$secs")
# Many tests never remove their temporary folders: they all get one folder made here, removed when the run ends.
own="$(mktemp -d "${TMPDIR:-/tmp}/run-ci-tests-tmp.XXXXXX")" && [ -n "$own" ] || { echo "run-ci-tests: COULD NOT RUN: mktemp failed (disk full?)" >&2; exit 69; }
trap '[ "$affected" -eq 0 ] || { unregen; rm -f "$chg" "$tsv"; }; rm -rf "$own"' EXIT
# A test that starts itself again without end must hit a process limit of its own, not the user's: soft limit = the user's processes
# when that test starts (threads on Linux, which counts them) + 800 (PERUN_TEST_NPROC_EXTRA), only ever lowering the present one. Root is exempt on Linux.
extra="${PERUN_TEST_NPROC_EXTRA:-}"
case "$extra" in ''|*[!0-9]*|??????*) extra=800 ;; *) extra=$((10#$extra)) ;; esac
threads=; [ "$(uname -s)" != Linux ] || threads=-L
export PERUN_RAIL_LOG=off  # a test that trips a guard is not a fire: it must not make a dead guard look alive (rail_log.py)
i=0 fail= told= gated=0 left= red=
[ "$affected" -eq 0 ] || gated="$(echo $al | wc -w)"  # the whole-tree gates lead $sel
for t in $sel; do
  [ -z "$fail" ] || [ "$i" -ne "$gated" ] || break  # a red gate: every gate ran, no suite starts
  # Counted before each test, as other programs of the user come and go during a long run. The kernel can count more than ps shows (the same user id in
  # another container): a limit under which nothing can start would fail every good test, so one trial process must start under it.
  if procs="$(ps -U "$(id -u)" $threads -o pid= 2>/dev/null)" && [ -n "$procs" ] && lim=$(($(wc -l <<<"$procs") + extra)) &&
    ( ulimit -S -u "$lim"; exec perl -e '$p = fork // exit 1; waitpid $p, 0 if $p' ) 2>/dev/null; then
    soft="$(ulimit -S -u)"; [ "$soft" = unlimited ] || [ "$soft" -gt "$lim" ] || lim=
  else
    [ -n "$told" ] || echo "run-ci-tests: cannot count this user's processes (ps failed or shows too few): tests run without a process limit of their own" >&2
    lim= told=1
  fi
  echo "== $t"
  # (a ci-test that truly needs the network exports PERUN_ALLOW_NET=1 itself; see scrub_env.sh)
  # scrubbed child env: no real gh login/token/network, no git hook vars, no CLAUDE* session vars (scrub_env.sh)
  ( [ -z "$lim" ] || ulimit -S -u "$lim"  # in a subshell: the runner itself keeps its limit and can still report
    case "$t" in
      *.py) TMPDIR="$own" SCRUB_PREFIXES="${SCRUB_PREFIXES:-CLAUDE}" bash .claude/skills/agentic-delivery/scripts/scrub_env.sh "${bound[@]}" python3 "$t" ;;
      *) TMPDIR="$own" SCRUB_PREFIXES="${SCRUB_PREFIXES:-CLAUDE}" bash .claude/skills/agentic-delivery/scripts/scrub_env.sh "${bound[@]}" bash -e "$t" ;;
    esac ) >"$own/.out"; r=$?; cat "$own/.out"  # a file, not a pipe: a helper that keeps the output open cannot hold the runner
  # a case the test left out: name the tool its SKIP line blames and look whether it is here, so "cannot run here" is never taken on trust
  while IFS= read -r s; do
    say=
    for w in $(grep -owE 'semgrep|opengrep|gitleaks|trufflehog|trivy|actionlint|zizmor|ruff|bandit|shellcheck|mobsfscan|ansible-lint|hyperfine|dash|k6|jq|go' <<<"$s" | sort -u); do
      if p="$(command -v "$w")"; then say="$say; $w IS installed ($p)"; else say="$say; $w not found on PATH"; fi
    done
    say="${say:-; no known tool named: check why it was left out}"
    left="${left}run-ci-tests: LEFT OUT in $t: $s [${say#; }]"$'\n'
  done < <(grep -aE '^SKIP($|[^A-Za-z])|installed.*: SKIP ' "$own/.out")
  [ "$affected" -eq 0 ] || res[$i]="$t=$r"
  i=$((i + 1))
  [ "$r" -eq 0 ] || { what=FAIL why=
    case "$r" in 126|127) what="COULD NOT RUN" why=" (a command is missing or not executable)" ;; esac
    ! grep -q 'No space left on device' "$own/.out" || what="COULD NOT RUN" why=" (no space left on device)"
    [ "$what" != FAIL ] || red=1
    line="run-ci-tests: $what $t$why$([ "$r" -ne 142 ] || echo " (timed out after ${secs}s)")${lim:+ (process limit $lim, PERUN_TEST_NPROC_EXTRA)}"; echo "$line" >&2; fail="$fail$line"$'\n'; }
done
if [ "$affected" -eq 1 ]; then  # a partial run proves nothing about HEAD: a receipt for the tree, never the last-known-good pointer
  unregen  # the receipt keys on the pre-rebuild tree
  after="$(python3 .claude/skills/agentic-delivery/scripts/lkg.py tree 2>/dev/null)"  # a suite that edits the tree makes the scanned state unknowable: no receipt
  if [ -n "$tree" ] && [ "$after" = "$tree" ]; then
    python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import lkg; sys.exit(lkg.record_affected_cli(sys.argv[2:]))' .claude/skills/agentic-delivery/scripts "$base" "$tree" ${res[@]+"${res[@]}"} || echo "run-ci-tests: affected receipt not recorded (ignored)" >&2
  else echo "run-ci-tests: affected receipt not recorded (the suites changed the working tree, or it could not be hashed)" >&2; fi
  printf '%s' "$left"
  # how much of the registry this run did not cover: selected but not started ("=-", a red gate) counts as left out
  list="$(git rev-parse --git-path perun-left-out.txt)" registered=0 missed=0 skipped=
  for t in $tests; do
    registered=$((registered + 1))
    case " ${res[*]-} " in *" $t=-"*) ;; *" $t="*) continue ;; esac
    missed=$((missed + 1)) skipped="$skipped$t"$'\n'
  done
  if [ "$missed" -gt 0 ]; then
    printf '%s' "$skipped" >"$list" 2>/dev/null || list="not written"
    echo "run-ci-tests: ran $((registered - missed)) of $registered registered test commands; left out: $missed (no changed file reaches them, or a red gate stopped the run; list: $list)"
  fi
  printf '%s' "$fail" >&2  # every red test again, as the last lines
  [ -z "$fail" ] || exit "${red:-69}"
  exit 0
fi
printf '%s' "$left"
[ -z "$fail" ] || { printf '%s' "$fail" >&2; [ -n "$red" ] || exit 69; exit 1; }
python3 .claude/skills/agentic-delivery/scripts/lkg.py record >/dev/null || echo "run-ci-tests: lkg record failed (ignored)" >&2
python3 .claude/skills/agentic-delivery/scripts/lkg.py verdict "$(python3 .claude/skills/agentic-delivery/scripts/lkg.py path)" >/dev/null || echo "run-ci-tests: lkg receipt does not verify against HEAD (ignored)" >&2
