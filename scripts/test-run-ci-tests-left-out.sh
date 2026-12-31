#!/usr/bin/env bash
# run-ci-tests.sh names each case a test left out, the tool its SKIP line blames, and whether that tool is installed. Offline fixture.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
W="$(mktemp -d "${TMPDIR:-/tmp}/dcr-left.XXXXXX")" || exit 1; trap 'rm -rf "$W"' EXIT
R="$W/repo"; mkdir -p "$R/scripts/ci-tests.d" "$R/.claude/skills/agentic-delivery/scripts" "$W/bin"
cp "$ROOT/scripts/run-ci-tests.sh" "$R/scripts/"
cp "$ROOT/.claude/skills/agentic-delivery/scripts/scrub_env.sh" "$R/.claude/skills/agentic-delivery/scripts/"
printf '#!/bin/sh\n' >"$W/bin/gitleaks"; chmod +x "$W/bin/gitleaks"
cat >"$R/scripts/ci-tests.d/a.sh" <<'T'
echo "SKIP gitleaks not installed"
echo "SKIP: scanners not here"
echo "PASS  the reaper SKIPs without ps"
T
: >"$R/.claude/skills/agentic-delivery/scripts/lkg.py"
echo "exit 0" >"$R/scripts/ci-gates.sh"; echo "# none" >"$R/.banlist.txt"  # stub privacy gate; the runner fails closed without one
out="$(cd "$R" && PATH="$W/bin:$PATH" bash scripts/run-ci-tests.sh 2>/dev/null)"
pass=0 total=0
has() { total=$((total + 1)); if grep -qF "$1" <<<"$out"; then pass=$((pass + 1)); else echo "FAIL  $1"; fi; }
has "LEFT OUT in scripts/ci-tests.d/a.sh: SKIP gitleaks not installed [gitleaks IS installed ($W/bin/gitleaks)]"
has "SKIP: scanners not here [no known tool named: check why it was left out]"
total=$((total + 1)); if [ "$(grep -c 'LEFT OUT' <<<"$out")" = 2 ]; then pass=$((pass + 1)); else echo "FAIL  a PASS line that mentions SKIPs is not a left-out case"; fi
printf 'exit 3\n' >"$R/scripts/ci-tests.d/b.sh"
total=$((total + 1)); if (cd "$R" && bash scripts/run-ci-tests.sh >/dev/null 2>&1); then echo "FAIL  a red test stays red through the capture"; else pass=$((pass + 1)); fi
rm "$R/scripts/ci-tests.d/b.sh"
printf '%s\n' "perl -MPOSIX -e 'fork and exit; setsid; sleep 8'" >"$R/scripts/ci-tests.d/c.sh"
total=$((total + 1)); t0=$SECONDS; (cd "$R" && bash scripts/run-ci-tests.sh 2>/dev/null) >"$W/out.c"  # not $( ): that would wait for the helper itself
if [ $((SECONDS - t0)) -lt 6 ]; then pass=$((pass + 1)); else echo "FAIL  a helper left with the output open holds the runner ($((SECONDS - t0))s)"; fi
echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
