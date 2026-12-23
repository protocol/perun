#!/usr/bin/env bash
# The line provision_tools.sh --print prints on Linux x86_64 without brew, run for real: each of gitleaks, trufflehog, semgrep, trivy,
# osv-scanner, bandit and ruff must be installed into ~/.local/bin and report one planted finding through review_checks.sh. Downloads the
# tools and their databases into a throwaway HOME, so it runs only in the Linux CI job (GITHUB_ACTIONS); elsewhere it prints SKIP and exits 0.
# Other rows of the line (gems, npm) may print FAILED; only the seven tools are asserted.
set -euo pipefail
if [ "${GITHUB_ACTIONS:-}" != true ] || [ "$(uname -s)-$(uname -m)" != Linux-x86_64 ]; then echo "SKIP - real Linux provisioning did not run (Linux x86_64 CI only)"; exit 0; fi
S=$(cd "$(dirname "$0")/.." && pwd)/.claude/skills/deep-code-review/scripts
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-plreal.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap '[ -n "$T" ] && rm -rf "$T"' EXIT
mkdir "$T/home" "$T/repo"; cd "$T/repo"
E=(env -i HOME="$T/home" PATH=/usr/bin:/bin TMPDIR="${TMPDIR:-/tmp}")
git init -q; git -c user.name=t -c user.email=t@example.com commit -q --allow-empty -m base; git branch base
mkdir app docker
tk=$(printf 'gh%s_%s' p a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8); printf 'token = %s\n' "$tk" >app/token.cfg # joined at run time: gitleaks, trufflehog
printf 'rules:\n  - id: acme-canary\n    languages: [generic]\n    severity: ERROR\n    message: fictional canary marker\n    pattern: ACME_SEMGREP_CANARY\n' >.semgrep.yml
echo ACME_SEMGREP_CANARY >app/sg.txt
printf 'import subprocess\n\n\ndef run(cmd):\n    subprocess.call(cmd, shell=True)\n' >app/canary.py # bandit B602, ruff S602
printf 'FROM alpine:latest\nRUN true\n' >docker/Dockerfile # trivy DS-0001, DS-0002
printf '{"name":"acme-canary","lockfileVersion":3,"requires":true,"packages":{"":{"name":"acme-canary","version":"1.0.0"},"node_modules/lodash":{"version":"4.17.15"}}}\n' >package-lock.json # osv-scanner
git add -A; git -c user.name=t -c user.email=t@example.com commit -q -m canaries
line=$("${E[@]}" bash "$S/provision_tools.sh" --print "$T/repo" 2>/dev/null)
"${E[@]}" bash -c "$line" || true
"${E[@]}" bash "$S/review_checks.sh" --base base >"$T/out" 2>"$T/err" || true
tail -n 15 "$T/err"; fail=0
for t in gitleaks trufflehog semgrep trivy osv-scanner bandit ruff-security; do
  if [ -x "$T/home/.local/bin/${t%-security}" ] && jq -e --arg t "$t" 'any(.[]; (.tool == $t and .rule != "not-checked") or any(.also[]?; .tool == $t))' "$T/out" >/dev/null
  then echo "ok - $t installed and reported its planted finding"; else echo "FAIL - $t: not installed or no finding"; fail=1; fi
done
exit "$fail"
