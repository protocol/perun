#!/usr/bin/env bash
# `ci-gates.sh rules` also reads a project's own AGENTS.md: an unenforced hard rule there fails like one in a
# SKILL.md, and a rule number used twice under one heading fails (#1592).
set -u
GATE="$(cd "$(dirname "$0")" && pwd)/ci-gates.sh"
W="${TMPDIR:-/tmp}/rules-agents.$$"; mkdir -p "$W" || exit 1
trap 'rm -r "$W" 2>/dev/null || true' EXIT
pass=0 fail=0
: >"$W/base.tsv"
t() {  # <want rc> <text the output must hold, or ""> <name> ; AGENTS.md on stdin
  local out rc
  cat >"$W/AGENTS.md"
  out="$(bash "$GATE" rules --baseline "$W/base.tsv" "$W" 2>&1)"; rc=$?
  if [ "$rc" -eq "$1" ] && case "$out" in *"$2"*) true ;; *) false ;; esac; then pass=$((pass+1))
  else fail=$((fail+1)); printf 'FAIL %s: rc=%s %s\n' "$3" "$rc" "$out"; fi
}
t 1 "AGENTS.md" "a hard rule with no script and no advisory mark fails" <<'EOT'
# Project
1. You MUST run the tests.
EOT
t 0 "" "a rule that names its script or is marked advisory passes" <<'EOT'
# Project
1. You MUST run the tests (scripts/run-tests.sh).

2. NEVER rename a public field (advisory).
EOT
t 1 "duplicate rule number 2" "a number used twice under one heading fails" <<'EOT'
## Rules
1. Keep it small.
2. Keep it typed.

A note between the items.

2. Keep it tested.
EOT
t 0 "" "numbers may restart under another heading, in code fences, and as all-ones markdown numbering" <<'EOT'
## Build
1. Compile.
2. Link.
## Ship
1. Tag.
2. Push.
```
2. Not a rule.
```
## Notes
1. One.
1. Two.
EOT
t 1 "duplicate rule number 2" "a ~~~ line inside a backtick block does not end the block" <<'EOT'
## Rules
1. Keep it small.
```
~~~
```
A note.
2. Keep it typed.
2. Keep it tested.
EOT
t 0 "" "a second list under one heading starts again at 1, and ~~~ blocks are no rules" <<'EOT'
## Build
1. Compile.
2. Link.

Then:

1. Sign.
2. Ship.
~~~
2. Not a rule.
~~~
EOT
t 1 "duplicate rule number 2" "1, 2, 3, 2 stays a duplicate" <<'EOT'
## Rules
1. A.
2. B.
3. C.
2. D.
EOT
echo "Tests: $pass/$((pass+fail))"; [ "$fail" -eq 0 ]
