#!/usr/bin/env bash
# review_checks.sh [--base REF] [--tests] [--fuzz] [--history] [--full] [--short] [--hygiene] [--only TOOL] [--timeout SECS] — run local, read-only analyzers over the files
# changed since REF (default origin/main, compared as REF...HEAD) and print findings as a JSON array on
# stdout: [{"file","line","rule","message","text","tool"}]. `text` ("rule: message") is the key
# scripts/score_review.py matches on. Findings are LEADS: verify each against the code before reporting.
# Diff mode (not --full or --history) adds "new": true|false|null to every row: its file+line is on a line REF...HEAD adds (rename-aware; line 0 and file-level rows are false); null for every row in a file whose working copy differs from HEAD (edited, staged or not, or untracked), since most rows read the working tree and the diff reads commits. No row is ever dropped; if a git read for the flags fails, the key is omitted and stderr says so.
# At a terminal (stdout is one) a person gets the counts per severity, the checks that did not run, the worst ten findings and the path of the JSON instead (lead_summary.py --person); a pipe or a file gets the JSON as before, and so does a terminal under REVIEW_JSON=1.
# Exit code 0 means the checks ran; it says nothing about the findings.
# --short (only with --full): the same scan and rows, but all rows go to leads.json and all messages to leads.log in a new private folder below $TMPDIR that is kept;
# stdout gets at most 9,000 characters (scripts/lead_summary.py). A run that breaks off says SCAN STOPPED on the screen and exits non-zero.
#
# Tools (linters, gitleaks, trufflehog, osv-scanner, semgrep, trivy): see references/method-situational.md. Each runs only when
# installed and only on matching changed files. Secrets are redacted and never printed; trufflehog runs offline (`--no-verification --no-update`) over the changed files (every tracked file under --full),
# 200 per call, with `--sarif`: unlike `--json` that output has no Raw, RawV2, Redacted or SecretParts, so a row carries the detector, file and line only; it skips the same template paths as gitleaks (no repo .gitleaks.toml) and retries a failed call file by file (a file that still fails is a not-checked row); osv-scanner runs offline on a warm DB (env REVIEW_OSV_DB_DIR, an exported OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY that already holds a seeded database,
# else the cache provision_tools.sh --print warms; no flag needed), or against the OSV API with env REVIEW_OSV=1 (network), and is not run with neither (exit 128, no package sources: skipped); codeql runs only with env REVIEW_CODEQL=1 (its license allows OSI-licensed code only), else one not-checked row;
# a lockfile with no osv-scanner/trivy result falls back to npm/pnpm/pip-audit (opt-in: REVIEW_OSV=1 or REVIEW_OSV_DB_DIR; it queries the registry), else a not-checked row; trivy is offline (TRIVY_DISABLE_TELEMETRY=true stops its telemetry ping). REVIEW_EXPLOIT_RANK=1 (network) orders SCA rows KEV, then EPSS.
# Suppression: semgrep, bandit, ruff-security and zizmor run with inline ignore comments off, and the last two without repository configuration (ruff --isolated, zizmor --no-config); the ruff lint pass is unchanged. A row whose line asks to
# be hidden is shown and counted on the closing lines; with reason text it is marked "suppressed-with-reason: low" (diff mode: only when the diff adds neither line). opengrep is the exception (not-checked row).
# The repository's own semgrep rules (.semgrep.yml or .semgrep) run as a second call that only adds rows (ids "repo.*"); if it fails, one not-checked row says so.
# REVIEW_SEMGREP_EXTRA adds local rule packs on top (':' separated, never downloaded).
# semgrep uses REVIEW_SEMGREP_CONFIG (the operator's rules, alone), else the bundled taint rules plus the p/default pack (never `--config auto`; the local snapshot provision_tools.sh --print warms stands in for the registry pack when present).
# If that pack errors or hangs to the timeout, that 200-file chunk reruns with the bundled rules alone (the later chunks too, unless an earlier pack run succeeded) and the run says so, so it never reads as a
# full clean: `semgrep(bundled-only)` under analyzers ran (and under partial and fixable in the closing line), `semgrep p/default pack (<why>)` under NOT RUN and a not-checked row, with the fix named (a warm
# snapshot: provision_tools.sh --print). That is the only report of the gap: no separate "missing tools" row.
# Tool hub: zizmor, actionlint, bandit, ruff-security (ruff check --select S), gosec, govulncheck, grype, syft (SBOM inventory, counted not scored), checkov, hadolint, kube-linter, kube-score, kubescape (NSA and CIS frameworks, local artifacts only), tflint, tfsec (Terraform, SARIF, no module download), ansible-lint (Ansible, offline, SARIF), pmd (Java security ruleset, offline, SARIF) and solhint (Solidity, built-in recommended rules only, SARIF), slither (Solidity, SARIF, forced plain solc, needs solc on PATH, never a project build), scorecard (local, four offline checks, whole repo), staticcheck (Go, offline), cargo-deny and cargo-audit (Rust, offline, local advisory DB only), brakeman, mobsfscan (Android/iOS source), psalm (PHP taint, local psalm.xml only), detect-secrets (changed files, no baseline, no verification, values never printed), njsscan (Node.js), sobelow (Elixir Phoenix, local source, no update check), flawfinder, cppcheck (C/C++, no build) and devskim (multi-language), eslint-security (the project's own local eslint only), kics (IaC), retire (retire.js: vulnerable vendored JS libraries, local advisory repo only), licensee (license inventory, counted not scored), cosign (verify-blob offline against a repo cosign.pub) (skillspector: SKILL.md, static --no-llm, SARIF; mcp-scanner and snyk-agent-scan are unverified, skipped) run from one registry
# (`hub=`); a matching changed file with the tool missing prints "NOT CHECKED: <tool> (install: <hint>)" on stderr, never a silent clean.
# Built-in, always on, no install: invisible_chars.py flags NUL/C0 control characters and bidi/zero-width/tag characters in changed text files (tool `invisible-chars`, with line and col;
# rows under fixture/test paths carry `[likely-fixture]`; third_party/, Pods/, bower_components/ and *.min.js are skipped; a `not-checked` row is unchecked surface). Perun's own installed files are left out and counted in one `own-files` `not-checked` row.
# Built-in too: committed_personal_data.py counts the distinct non-reserved email addresses in each changed file (third_party/, Pods/, bower_components/ and *.min.js are skipped, as for invisible-chars), binary data included,
# and reports a file with 10 or more (tool `committed-data`, rule `email-addresses`; the row carries counts only, never an address or domain, and starts `likely fixture:` for a test path whose addresses are mostly placeholder-style or on reserved domains). Addresses spread thin are summed over the files that stay below 10: 50 or more
# distinct give one `email-addresses` row with the path `.`. `not-checked` = unreadable, over the 32 MiB read cap, or, under the threshold, a file in a format whose pages can hide addresses (parquet, arrow, orc, zip, gzip,
# zstd, xz, 7z, lz4, bzip2, avro, pdf, zlib; the list and its ceilings are in committed_personal_data.py). gitleaks looks for secrets, not for exported personal data.
# REVIEW_ROW_KEY=1 (audit_sweep.py sets it and prints no message) adds to a row that leaves out an address or a command a hash of it, so that a swapped one is a new finding there.
# Built-in too, base mode only (a --full scan has no diff): sibling_sweep.py lists the unchanged call sites, in non-test code, of a function whose call arguments the diff changed elsewhere (tool `sibling-sweep`,
# rule `unchanged-sibling-call`, message starts "lead:"): the sibling route a fix may have missed. Leads to open, never findings; a name with more than 25 call sites is skipped; scope and ceilings are in its docstring.
# Weak-hash rows (bandit B324, ruff S324 and rows merged with them) carry CWE-328. Semgrep's Flask make-response-with-unknown-content, and bandit B608 where ruff S608 ran and does not report the same line, are leads (message starts "lead:"; row_grade.py).
# gitleaks and the JSON check run once per changed file in diff mode, but as one batched scan/process under --full or when the diff exceeds REVIEW_BATCH_MIN files (default 200; findings are identical, filtered to the changed files).
# REVIEW_DEAD_HOSTS=1 (opt-in) also asks the name service whether the host of each web address in a changed file exists (line_leads.py; rule dead-host). It sends those host names to the resolver.
# REVIEW_OFFLINE=1 makes no registry or advisory network call (the semgrep p/default pack download, a cached snapshot still runs; dep-currency: registry.npmjs.org, proxy.golang.org, endoflife.date, OSV, KEV; the npm/pnpm/pip audit fallback; govulncheck's vuln DB): each is a not-checked row "offline", REVIEW_OSV is ignored, go gets GOPROXY=off, REVIEW_EXPLOIT_RANK and REVIEW_SCORECARD are ignored. Only the exact value 1 turns it on. org_audit_driver.py sets it whenever ORG_AUDIT_TOKEN is set.
# `--full` scans every tracked file (base = git's empty tree) instead of a diff; it also runs tenant_scope_check.py (SKIPPED without a *.prisma) and route_auth_map.py. route_auth_map.py also runs on a diff review that touches code, over HEAD and the merge-base: a route is listed unless the merge-base already lists it (same file after a git rename, severity, method, path, router object and imported wrapper name, counted per route; `new`: true); rows that name no single route are listed, except that rows for Go, Java, Kotlin, PHP or Django files the diff does not touch are counted in one row, and a failed base run is a not-checked row. route_auth_map.py (tool `route-auth`, rule `missing-auth`: a state-changing HTTP handler, raw node:http or fetch-handler pathname-and-method dispatch included, with no authentication evidence; rule `auth-unproven`: a `lead:` row for evidence that is only an unknown verify* call or guard, or a read by id with no sign-in; a state-changing route in a language it does not judge (Go, Spring, PHP, Django urlconf) is a not-checked row, SKIPPED only without handlers or such routes), header_config.py (tool `header-config`: a security header the repo config never names, a lead to confirm with dynamic_probe.py; SKIPPED without a supported web app; a package.json, .conf file or directory it could not read gives not-checked rows instead) and attempt_limit_map.py (tool `attempt-limit`, rule `missing-attempt-limit`: a password, one-time-code or reset-code check with no attempt-limit evidence in its file or package, a lead to confirm with dynamic_probe.py --rate-endpoint; SKIPPED without a credential check or sign-in route) and insecure_defaults.py (tool `insecure-defaults`, rules `default-on-security-flag`, `fail-open-exception`, `tls-verify-off`, `jwt-unverified`, `debug-on-default`, `cors-wildcard-credentials`: a literal insecure default or fail-open path, a lead; SKIPPED without source files) and cost_limit_map.py (tool `cost-limit`, rules `missing-cost-limit` and `unbounded-body`: an LLM or paid-API proxy, email or SMS send, upload, search, export or client-sized-page handler with no rate or quota limit evidence in its file or package, or a handler that reads the whole request body, or a body-parser limit of 10 MB or more, with no byte cap; a lead to confirm with dynamic_probe.py --rate-endpoint; SKIPPED without an HTTP handler) and csrf_cookie_map.py (tool `csrf-cookie`, rules `missing-csrf-protection`, `missing-cookie-flags` and `csrf-samesite-only`: a cookie-session state-changing handler with no anti-forgery token, Origin check or CSRF layer, a session cookie set without Secure, HttpOnly or SameSite, or handlers left unlisted only because of SameSite; a lead to confirm by reading the handler; SKIPPED without an HTTP handler or cookie) and ownership_sibling_check.py (tool `ownership`, rule `ownership-sibling`: a handler that loads a record by a client-sent id where a sibling handler of the same file checks ownership, a lead to confirm by reading the handler; a file it could not read is a not-checked row) and route_auth_map.py --privileged (tool `privileged-route`, rule `privileged-route`: an admin or role-changing route guarded by authentication alone, with no role or permission check; a lead to confirm by reading the handler; the same run's tool `ownership`, rule `missing-ownership-check` rows: an authenticated NestJS update or delete by client-sent id, or a write of a client-sent owner id, whose member and called service method never compare the requester to the owner; a route where the scan read a check is a rule `ownership-check-read` row naming the class and match read, because check reading is a hint, never a reason to hide a route; a file whose route-like decorator gave no route is a tool `privileged-route` not-checked row). gitleaks runs once over the working tree, then (tool `gitleaks-history`) over the last REVIEW_HISTORY_MAX commits of HEAD (default 1000; 0 = skip, listed as "history not scanned"), so a secret removed from the tree but still in history is reported. gitleaks drops
# fingerprints listed in the repo's .gitleaksignore (as of BASE, HEAD under --full); history reads .gitleaks.toml as of BASE. Airtable object IDs (rec/app/tbl/fld/viw + 14 alnum) are allowlisted for airtable-api-key on gitleaks >= 8.25.1.
# gitleaks generic-api-key hits tagged likely-fixture collapse to one summary row when a group has >3: per top fixture dir (tagged likely-fixture) for hits under a fixture dir, else per file (rule `generic-api-key-summary`, first hit as line) for any other file; bandit B101 (assert), ruff S101 (the same) and ruff F821 (undefined name) hits collapse per file the same way when a file has >3 (rules `B101-summary`, `S101-summary`, `F821-summary`; the F821 message names the undefined names); a semgrep `github-actions-mutable-action-tag` row is dropped when zizmor flagged the same file:line as `unpinned-uses` (one defect, two tools); every other rule, and name-only matches, stay rows; REVIEW_FIXTURE_ROWS=all lists every hit, and REVIEW_FIXTURE_ROWS=secrets (audit_sweep.py, whose stored fingerprints are one per row) keeps every secret row single.
# A diff review also runs gitleaks over the commits BASE..HEAD; `--history` lists that pass as its own scanner (`--full-history`: the whole history). node_modules, vendor, build
# dirs and .claude/worktrees are never scanned (one `review-scope` not-checked row names those that hold code); each heavy scanner takes the heavy lease only when it runs (waits
# REVIEW_LEASE_WAIT s, default 120) and releases it afterwards. If the lease is still full after the wait the scanners
# run degraded without the lease (`nice -n 19` when nice works, plus `--jobs 1` for semgrep and `--parallel 1` for trivy,
# dropped on a crash and retried once) and the summary labels them "(degraded: lease full, ...)"; REVIEW_LEASE_FULL=skip restores the old skip.
# Rows of two independent engines on one file within 3 lines with the same CWE carry "tier": "corroborated" and are listed first; no row is dropped.
# bandit, gosec, semgrep, njsscan, CodeQL and the secret scanners rows carry a CWE where the tool's own output names one; other rows (eslint-security among them) do not.
# A summary "N findings; N files excluded; analyzers ran: ...; skipped (not installed): ..." goes to stderr (N counts every row but the not-checked ones, which are surface nobody covered, not findings; lead rows such as `unchanged-sibling-call` and `header-not-found` count in N too; a "K not-checked row(s)" line follows when there are any), then "NOT RUN: <tool> (<why>), ..." (or "none"); a tool
# that timed out, crashed or (REVIEW_LEASE_FULL=skip) lost the lease is listed there (once, with a not-checked row on stdout) and never under "ran", so it cannot read as zero findings; a tool that is merely not installed stays under "skipped (not installed)". `--tests` also runs the command
# declared in env REVIEW_TEST_CMD (opt-in; it executes project code). `--fuzz` (or env REVIEW_FUZZ=1; never implied by --full or --full-history) also runs each Go native fuzz target: it executes repo code, so it is explicit opt-in, like --tests. Never installs anything. A missing tool
# or a timeout prints "review_checks: not run: <tool> (<why>)" on stderr and is not a failure. A semgrep scan that emitted findings but
# reported errors prints "review_checks: partial: semgrep ran ..." instead (never "not run"), whatever the error level (a warn-level parse error still makes the scan partial). That line ends with the error counts (N errors on M of S scanned files, by type and level) and each errored file is a not-checked row (path, line 0; 20 per 200-file chunk at most, then one row with the path `.` for the rest, naming the first path left out so two chunks never share a row; an error with no path is counted, not rowed). A semgrep chunk with errors and zero results is "partial" when every error names a path and some scanned file raised no error, and "not run" when every scanned file errored or any error has no path (the unread files are then unknown, so the chunk counts as not scanned and no row names a file). A hub tool that reports a file outside its scanned list is "not run" (paths do not line up), never a clean. tsc also resolves the repo-local node_modules/.bin/tsc (cwd or git toplevel only), run only when REVIEW_TEST_CMD is set.
# Offline caches that scripts/provision_tools.sh --print warms once, outside the sandbox, are used when present: the osv-scanner offline DB
# (unless REVIEW_OSV_DB_DIR or REVIEW_OSV=1 choose a mode), the trivy DB (trivy always runs offline) and a local semgrep p/default snapshot.
# A closing "ran X / wired Y scanners" stderr line names the scanners that had work this run, those that did not run, those that ran with a partial
# scope (trivy secret-only, semgrep with errors or bundled-only) and which a provision fixes (a missing tool, a cold cache, semgrep bundled-only); wired also counts shellcheck, ruff/pyflakes and (with --history, or when the pass failed) gitleaks-history,
# which provision_tools.sh cannot install, so they can be "not run" but never "fixable". The same summary is recorded best-effort in
# <git-common-dir>/review-checks-last.json for perun_doctor.py.
# guarddog (optional, offline, never installs or fetches): the npm packages a changed package-lock.json newly adds (against the merge-base lock; a bump counts) that are already
# installed under node_modules at the locked version get `guarddog npm scan` (hasInstallScript packages first; cap 25 and REVIEW_GUARDDOG_BUDGET seconds in all, default 300; threat-* rules only,
# each lead tagged [heuristic]; every package left unscanned is named in a not-checked row). A newly added lock entry with hasInstallScript is a lead of its own; see references/tool-hub.md.
# All temp files live in one private mktemp -d dir per run, removed on exit.
# Each tool run is timeboxed (default 60s); a semgrep chunk whose p/default pack hangs spends a second timebox on the bundled-rules rerun. Exit 0 even with findings; 2 on usage/unresolvable base.
# An interrupted run (HUP, INT, TERM) stops its scanner, prints the finished rows and one line that names the rest, and exits 129, 130 or 143.
# A run that breaks off prints the finished rows, says SCAN STOPPED and exits non-zero.
set -euo pipefail
# without HOME (unset or empty) `set -u` would end the scan: a file stands in, below which not even root can write, so each tool gets a temporary home
[ -n "${HOME:-}" ] || export HOME=/dev/null
# pipx and `uv tool` install into ~/.local/bin, which a sandboxed shell's PATH may lack: append it so provisioned scanners are found (DCR_USER_BIN overrides; empty disables)
lb=${DCR_USER_BIN-${HOME:-/nonexistent}/.local/bin}
case ":$PATH:" in *":$lb:"*) ;; *) [ -z "$lb" ] || [ ! -d "$lb" ] || PATH=$PATH:$lb ;; esac
# dotnet/composer/mix tool installs (provision_tools.sh) land in their own dirs; add each that exists (empty DCR_USER_BIN disables)
for td in .dotnet/tools .composer/vendor/bin .config/composer/vendor/bin .mix/escripts; do
  td=${HOME:-/nonexistent}/$td; [ -z "$lb" ] || [ ! -d "$td" ] || case ":$PATH:" in *":$td:"*) ;; *) PATH=$PATH:$td ;; esac
done

repo=. base=origin/main tests=0 fuzz=0 hist=0 hyg=0 tmo=60 ran="" nr="" failed="" missing="" gap="" dg="" w1="" nice19=0 lease=ok leased=0 full=0 wr=0 hmax= cov="" wired="" wiredx="" short=0 ld="" only=""
while [ $# -gt 0 ]; do
  case "$1" in
    --base) base=${2:?--base needs a ref}; case "$base" in -*) echo "review_checks: --base must not start with '-'" >&2; exit 2 ;; esac; shift 2 ;;
    --timeout) tmo=${2:?--timeout needs seconds}; shift 2 ;;
    --tests) tests=1; shift ;;
    --fuzz) fuzz=1; shift ;;
    --repo) repo=${2:?--repo needs a dir}; [ -d "$repo" ] || { echo "review_checks: --repo: not a directory: $repo" >&2; exit 2; }; shift 2 ;; # replaces `cd DIR && review_checks.sh` (bash guards block chains)
    --history) hist=1; shift ;;
    --hygiene) hyg=1; shift ;;
    --short) short=1; shift ;;
    # --only TOOL: start that one scanner (a tool name as in the rows); no other external scanner starts, so their silence says nothing
    --only) only=${2:?--only needs a tool name}; shift 2; echo "review_checks: --only $only: other scanners were not run" >&2 ;;
    --full) wr=1 full=1 hmax=${REVIEW_HISTORY_MAX:-1000}; shift ;;
    --full-history) hist=1 full=1; shift ;;
    # --list-tools: every tool name this script can run (the names after run_one, the lint choice, the hub= array), read from its own source, for the org driver's timeout report
    --list-tools) { grep -oE 'run_one +[a-z][a-z0-9_-]*|ln=[a-z]+' "$0" | sed -E 's/^(run_one +|ln=)//'; sed -n "/^hub=(/,/^)/p" "$0" | grep -oE "^  '[a-z0-9_-]+" | tr -d " '"; } | grep -vxE 'exit|tests' | sort -u; exit 0 ;;
    *) echo "usage: review_checks.sh [--repo DIR] [--base REF] [--tests] [--fuzz] [--history] [--full] [--short] [--hygiene] [--only TOOL] [--timeout SECS]" >&2; exit 2 ;;
  esac
done
case "$tmo" in ''|*[!0-9]*) echo "review_checks: --timeout must be an integer" >&2; exit 2 ;; esac
here=$(cd "$(dirname "$0")" && pwd)
person=; [ "$short" = 1 ] || [ "${REVIEW_JSON:-}" = 1 ] || [ ! -t 1 ] || person=--person # a terminal: the rows go to a file, as under --short
if [ "$short" = 1 ]; then
  [ "$wr" = 1 ] || { echo "review_checks: --short needs --full (a diff scan is short already)" >&2; exit 2; }
  trap 'r=$?; echo "review_checks: SCAN STOPPED before its end (exit $r): nothing was scanned" >&2; exit $((r ? r : 1))' EXIT # replaced below, once there is more to clean up
fi
# REVIEW_OFFLINE=1: no registry or advisory lookup leaves the host (private repos must not leak dependency or module names). The online-only checks
# (dep-currency, the npm/pnpm/pip audit fallback, govulncheck) become not-checked rows "offline"; osv-scanner runs only against a local REVIEW_OSV_DB_DIR; go never fetches.
if [ "${REVIEW_OFFLINE:-}" = 1 ]; then REVIEW_OSV=; export GOPROXY=off GOSUMDB=off GOPRIVATE='*' GONOSUMDB='*' GOTOOLCHAIN=local
  for v in REVIEW_EXPLOIT_RANK REVIEW_SCORECARD REVIEW_DEAD_HOSTS; do [ "${!v:-0}" != 1 ] || { echo "review_checks: NOT CHECKED: $v=1 ignored (offline: REVIEW_OFFLINE=1)" >&2; }; unset "$v"; done
fi
# A dead proxy for hub scanners that call out although nothing they report depends on it, and have no switch: kics asks api.github.com for the
# latest release, scorecard --local asks the image registry for digests of unpinned images (remediation text the rows never carry). Port 0: nothing can listen there, so the call always fails at once.
nonet=(HTTPS_PROXY=http://127.0.0.1:0 https_proxy=http://127.0.0.1:0 HTTP_PROXY=http://127.0.0.1:0 http_proxy=http://127.0.0.1:0 NO_PROXY= no_proxy=)
cd "$repo"
if [ "$wr" = 1 ]; then base=$(git hash-object -t tree /dev/null); ref=HEAD # whole repo: every tracked file against the empty tree
else ref=$base; git rev-parse --verify -q "$base^{commit}" >/dev/null || { echo "review_checks: unresolvable base '$base'" >&2; exit 2; }; fi
cd "$(git rev-parse --show-toplevel)"
root=$PWD

# One private per-run dir (mode 700) holds every temp file, so concurrent runs sharing $TMPDIR never touch each other's files.
td=$(mktemp -d "${TMPDIR:-/tmp}/review.XXXXXX") && trap 'r=$?; trap "" HUP INT TERM; [ "$short" = 0 ] || echo "review_checks: SCAN STOPPED before its end (exit $r): nothing was scanned" >&2; rm -rf "$td" || true; exit $((r ? r : 1))' EXIT || exit 2 # a signal must not stop the removal, nor a failed removal change the exit code
# A signal ends the run (the EXIT trap still removes $td); cut_short replaces these once there are rows to report.
trap 'exit 129' HUP; trap 'exit 130' INT; trap 'exit 143' TERM
raw=$td/raw out=$td/out ans=$td/ans log=$td/log tsv=$td/tsv lf=$td/lf rep=$td/rep gla=$td/gla gli=$td/gli
sgh=$(mktemp -d "$td/review-sg.XXXXXX") # semgrep HOME: the macOS agent sandbox denies writes to ~/.semgrep
sgenv=(env HOME="$sgh" XDG_CACHE_HOME="$sgh" SEMGREP_USER_HOME="$sgh" SEMGREP_SEND_METRICS=off) # for a scanner that starts semgrep
: >"$raw"; : >"$out"; : >"$ans"; : >"$log"; : >"$tsv"; : >"$lf"; : >"$rep"; : >"$gla"; : >"$gli"
# Vendored, build and worktree dirs are never scanned (a changed file under them is dropped here, for every tool).
XRE='(^|/)(node_modules|\.claude/worktrees|vendor|dist|build|\.git|\.venv|venv|target|__pycache__)/'
# unborn HEAD (empty repo): no files, the "0 files" line below says so
if [ "$wr" = 1 ]; then all=; git rev-parse --verify -q HEAD >/dev/null && all=$(git -c core.quotePath=false diff --name-only --diff-filter=ACMR "$base" HEAD); else all=$(git -c core.quotePath=false diff --name-only --diff-filter=ACMR "$base"...HEAD); fi
files=$(printf '%s\n' "$all" | grep -Ev "$XRE" || true)
printf '%s\n' "$all" >"$td/all" # for the closing step's review-scope row
# Perun's own installed files are left out, decided by content alone: a file under <host>/skills/ that is byte-identical to the same file of the
# Perun copy running this script. No project marker, ignore file or folder name switches a check off. An installed copy shares its skills/ folder
# with files Perun never shipped, so only a file that the installer's record (.claude/.perun-install.json) lists with this very hash is Perun's own;
# without a readable record, or with one that git does not list as an untracked file of this project, nothing is left out: the installer keeps its
# record out of git, so a tracked one (in any spelling, or behind a link) came with a commit, maybe of the branch under review. A source checkout or plugin outside the scanned repo holds only Perun's files and needs no record.
# Perun's own repository is read in full. $td/own feeds the closing step, which drops whole-tree analyzers' rows and counts the files.
: >"$td/own"
if ! { [ -f install.sh ] && [ -f .claude-plugin/plugin.json ] && grep -qs '"name": "perun"' .claude-plugin/plugin.json; } && command -v python3 >/dev/null; then
  git ls-files -z -co -- ':(glob)**/.*/skills/**' | python3 -I -c '
import filecmp, hashlib, json, os, re, subprocess, sys
top = os.getcwd(); os.chdir(sys.argv[1]); root = os.getcwd(); os.chdir(top)  # as the system spells them: a shell keeps the letter case that somebody typed
inside = root.startswith(os.path.join(top, ""))
home, rec = os.path.dirname(os.path.dirname(root)), {}  # home: the folder that holds .claude/, for every host folder (.agents/skills, ...)
record = os.path.realpath(os.path.join(home, ".claude", ".perun-install.json"))
try:
    if inside and not subprocess.run(["git", "-c", "core.ignorecase=true", "ls-files", "-o", "--", ":(literal)" + record], capture_output=True).stdout: raise OSError("not an untracked file")
    d = json.load(open(record))
    rec = {**d.get("files", {}), **{s + "/" + n: h for s, v in d["skills"].items() for n, h in v.items()}}
except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
    try:
        if not inside and "\"name\": \"perun\"" in open(os.path.join(home, ".claude-plugin", "plugin.json")).read(): rec = None
    except (OSError, ValueError): pass
names = sys.stdin.buffer.read().decode("utf-8", "surrogateescape").split("\0")
cut = {n[:i] for n in names for i, c in enumerate(n) if not c.isprintable()}  # an analyzer row can cut such a name at that character: the file left over is read
for p in names:
    m = re.search(r"(?:^|/)\.(?:claude|cursor|agents|codex|gemini|opencode|github|windsurf|hermes|kiro|cline|roo|factory|qwen|grok)/skills/(.+)$", p)
    if not m or not p.isprintable() or "\ufffd" in p or p in cut or os.path.islink(p) or not os.path.isfile(p): continue  # the closing step splits at line breaks and replaces bad bytes: such a name could stand for another file
    rel = m[1]; refs = [os.path.join(root, rel)]
    if rec is not None and ".claude/skills/" + rel not in rec: continue  # never opened: it can be of any size
    if rel in ("deep-code-review/references/standards-index.md", "deep-code-review/references/example-review-report.md"):
        refs.append(os.path.join(root, "..", "..", "docs", os.path.basename(rel)))  # a source checkout: install.sh copies these two from docs/
    try:  # an unreadable file is not left out; the others still are
        if not any(os.path.isfile(r) and filecmp.cmp(p, r, shallow=False) for r in refs): continue
        if rec is not None and rec.get(".claude/skills/" + rel) != hashlib.sha256(open(p, "rb").read()).hexdigest(): continue
    except OSError: continue
    sys.stdout.buffer.write((p + "\n").encode("utf-8", "surrogateescape"))
' "$here/../.." >"$td/own" || : >"$td/own"
fi
# Whole-file noise paths for the code scanners only (semgrep, bandit, ruff-security): test doubles and sample data hold deliberately unsafe code. Secret scanners still read them.
# Whole-repo audits (--full) only: a file in a PR diff is never skipped (a change could hide a vuln there). REVIEW_NOISE_RE replaces the ERE; set it empty to scan these paths too.
# noise F: true when F is excluded. Every skipped file is counted on stderr and its folder becomes a not-checked row, never silent.
NRE=${REVIEW_NOISE_RE-'(^|/)(mocks|fixtures|e2e|__mocks__|testdata)/'}
noise() { [ "$wr" = 1 ] && [ -n "$NRE" ] && [[ $1 =~ $NRE ]]; }
# nskip TOOL FILES: report skipped noise files (one per line, --full only) as one not-checked row per skipped folder plus a stderr file count.
nskip() { echo "review_checks: $1 skipped $(printf '%s\n' "$2" | grep -c .) file(s) under mocks/, fixtures/, e2e/, __mocks__/ or testdata/ in the --full audit (REVIEW_NOISE_RE): NOT CHECKED" >&2; while IFS= read -r f; do add "$1" "$f" 0 not-checked "noise path excluded by REVIEW_NOISE_RE, not scanned"; done <<<"$(while IFS= read -r f; do [[ $f =~ $NRE ]] && m=${BASH_REMATCH[0]} && [ "${m%/}" != "$m" ] && f=${f%%"$m"*}$m; printf '%s\n' "$f"; done <<<"$2" | sort -u)"; }
# counted before Perun's installed files leave $files: nex is the excluded paths only
nex=$(( $(printf '%s\n' "$all" | grep -c . || true) - $(printf '%s\n' "$files" | grep -c . || true) )) # grep -c exits 1 at a count of 0, which set -e would turn into a silent exit
[ ! -s "$td/own" ] || files=$(printf '%s\n' "$files" | LC_ALL=C awk 'NR==FNR {o[$0]; next} !($0 in o)' "$td/own" -)
# One-per-line copy of $files for exact-line membership tests: grep reads this file, never a pipe (a `printf | grep -q` that matches early
# SIGPIPEs the writer, and pipefail then drops the match once the list outgrows the pipe buffer).
printf '%s\n' "$files" >"$td/files"
# bt=1: batch the per-file scanners (one gitleaks scan, one JSON-validating process) under --full or when the diff exceeds REVIEW_BATCH_MIN files (default 200): per-file gitleaks/jq took 3,875 s/528 s on a 95.7k-file diff.
bt=$wr; [ "$(grep -c . "$td/files" || true)" -le "${REVIEW_BATCH_MIN:-200}" ] || bt=1
[ -n "$files" ] || echo "review_checks: 0 files in diff (empty, or only excluded paths or Perun's installed files); nothing to scan$([ "$full" = 1 ] || echo ' in the tree; the commits since BASE still go to the secret scan')" >&2
rc=0
[ -z "$files" ] || wired+=" gitleaks trufflehog semgrep trivy" # scanners with work this run (any changed file); osv-scanner and the hub add theirs below
# wiredx: scanners that count toward "wired" but that provision_tools.sh cannot install, so they are never "fixable": shellcheck, ruff/pyflakes, gitleaks-history
# --full also scans the last REVIEW_HISTORY_MAX (default 1000) commits of HEAD; 0 = off, said in the NOT RUN list. --history and --full-history keep their ranges.
[ "$hist" = 0 ] || hmax=
case $hmax in *[!0-9]*) hmax=1000 ;; esac
if [ -n "$hmax" ]; then
  if [ "$hmax" -eq 0 ] 2>/dev/null; then echo "review_checks: history not scanned (REVIEW_HISTORY_MAX=0)" >&2; nr+="${nr:+, }gitleaks-history (history not scanned: REVIEW_HISTORY_MAX=0)"; else hist=1; fi
fi
[ "$hist" = 0 ] || wiredx+=" gitleaks-history"

# Existing changed files matching extended regex $1, one per line.
changed() { { printf '%s\n' "$files" | grep -E "$1" || true; } | while IFS= read -r f; do [ -f "$f" ] && printf '%s\n' "$f"; done; true; }
# A skip also lands in the JSON as a not-checked row (hub: under $hubtool; else under the tool) so `[]` never hides a tool that did not run.
# Unless merely not installed (that has its own list) it joins the failed set (subtracted from "ran" at print, so a later good file cannot
# re-list it) and the deduped "NOT RUN" list.
# ponytail: per-file tools (shellcheck) leave "ran" when any one file fails, the safe direction.
skip() {
  [ -z "${skq:-}" ] || { skq=$2; return 0; } # quiet probe (trufflehog's file-by-file retry): keep the reason for the caller, report nothing yet
  [ -z "$only" ] || [ "${hubtool:-$1}" = "$only" ] || [ "${hubtool:-$1}" = "$only-history" ] || return 0 # left out by --only and never started: its "reason" would be made up
  echo "review_checks: not run: $1 ($2)" >&2; [ -z "${hubtool:-}" ] || add "$hubtool" "" 0 not-checked "$2"
  [ "$2" = "not installed" ] && return 0
  [ -n "${hubtool:-}" ] || add "$1" "" 0 not-checked "$2"
  case " $missing " in *" $1 "*) return 0 ;; esac
  failed+=" $1"; case ", $nr, " in *", $1 ($2), "*) ;; *) nr+="${nr:+, }$1 ($2)" ;; esac
}
# Run "$@" under a $tmo-second timebox (tbox: stdout -> $ans, the tool's answer, and stderr -> $log; then both, answer first, -> $out). With no timeout(1) or gtimeout (stock macOS) perl forks it into its own
# process group and sends SIGTERM to that group at the deadline (exit 124), as timeout(1) does, so a grandchild that still holds the output pipe
# dies too: a SIGALRM kept across exec does not stop a Go binary (gh, gosec, actionlint), the Go runtime ignores it.
# A TERM, INT or HUP sent to perl is passed on to the group. A failed exec exits 127 and a child killed by a signal exits 128+N, never a silent 0.
tperl='$t=shift; $p=fork // exit 127; unless ($p) { $SIG{INT}=$SIG{QUIT}="DEFAULT"; setpgrp(0,0); exec @ARGV or exit 127 } setpgrp($p,$p); $SIG{ALRM}=sub{kill "TERM",-$p; exit 124}; $SIG{$_}=sub{kill "TERM",-$p; for(1..20){last if waitpid($p,1); select undef,undef,undef,0.1} kill "KILL",-$p; exit 143} for qw(TERM INT HUP); alarm $t; waitpid $p,0; exit($? & 127 ? 128 + ($? & 127) : $? >> 8)'
tlim() {
  if command -v timeout >/dev/null; then timeout "$tmo" "$@" 3>&- 4>&-
  elif command -v gtimeout >/dev/null; then gtimeout "$tmo" "$@" 3>&- 4>&-
  else perl -e "$tperl" "$tmo" "$@" 3>&- 4>&-; fi
}
# The scanner runs in the background and the shell waits for it: a trapped signal ends a wait at once, but is held back while a foreground command runs.
# It is the only background job of this script: cut_short finds it with `jobs -p`. A background command of a script ignores SIGINT; `set -m` while it
# starts prevents that for the project's own code, whose tests may rely on Ctrl-C (not for scanners: bash 3.2 then prints a setpgid error now and then).
tbox() {
  local r=0 w one=
  case $tool in tests|fuzz) set -m ;; esac
  if command -v timeout >/dev/null; then w=(timeout "$tmo"); elif command -v gtimeout >/dev/null; then w=(gtimeout "$tmo"); else w=(perl -e "$tperl" "$tmo"); fi
  # One stream where the order of lines matters to a reader, and for the once-per-file checks that never answer in JSON.
  case $tool in tests|fuzz|bash-n|jq|py_compile|node-check|go-vet|tsc) one=1 ;; esac
  if [ -n "$one" ]; then "${w[@]}" "$@" <&0 >"$out" 2>&1 3>&- 4>&- &
  else "${w[@]}" "$@" <&0 >"$ans" 2>"$log" 3>&- 4>&- & fi
  set +m; wait $! || r=$?
  # The echo: a log line never continues the last line of an answer that has no newline. A failed join is not a run (125); a time limit stays one.
  [ -n "$one" ] || { cat "$ans" && { [ -z "$(tail -c1 "$ans")" ] || echo; } && cat "$log"; } >"$out" || case $r in 124|142) ;; *) r=125 ;; esac
  return "$r"
}
# have TOOL: 0 when installed, else prints the not-run line.
# Heavy scanners take the machine-wide heavy lease (held by this shell) lazily, only once installed and about to run, so
# concurrent sessions queue instead of piling on; lease_drop frees it after the last one. Waits REVIEW_LEASE_WAIT s
# (default 120) then runs the scanner degraded and unleased (REVIEW_LEASE_FULL=skip: reports it skipped instead), so a
# busy host never leaves a security coverage hole. Fail open: no perun_policy.py (review-only install) or an
# unexpected exit from it (reported once) means no gate.
pp="$here/../../agentic-delivery/scripts/perun_policy.py"
lease_take() {
  [ "$leased" = 1 ] && return 0
  case $lease in none|degraded) return 0 ;; full) return 1 ;; esac # none: policy unusable (reported once), the scanner runs; degraded/full: already waited REVIEW_LEASE_WAIT
  [ -f "$pp" ] && command -v python3 >/dev/null || return 0
  local w=${REVIEW_LEASE_WAIT:-120} r
  while :; do
    # stdout to a file, not $(...): the lease pid is the caller's parent, which must stay this shell. A full lease is
    # exit 1 AND stdout "FULL"; python also exits 1 on any uncaught exception (traceback, no FULL), which is a policy failure.
    r=0; python3 "$pp" heavy-acquire >"$lf" 2>/dev/null || r=$?
    [ "$r" != 1 ] || [ "$(cat "$lf")" = FULL ] || r=70
    case "$r" in
      0) leased=1; return 0 ;;
      1) if [ "$w" -le 0 ]; then
           [ "${REVIEW_LEASE_FULL:-}" != skip ] || { lease=full; return 1; }
           echo "review_checks: heavy lease full after ${REVIEW_LEASE_WAIT:-120}s; heavy scanners run degraded without the lease (set REVIEW_LEASE_FULL=skip to skip them)" >&2; lease=degraded
           # nice unusable (missing, or sandbox setpriority EPERM warns on stderr): run degraded without it and without the "nice 19" label
           if np=$(nice -n 19 true 2>&1) && [ -z "$np" ]; then nice19=1; fi; return 0
         fi; sleep 5; w=$((w - 5)) ;;
      *) echo "review_checks: not run: lease (policy rc=$r); heavy scanners run without a lease" >&2; lease=none; return 0 ;;
    esac
  done
}
lease_drop() { [ "$leased" = 1 ] && { python3 "$pp" heavy-release >/dev/null 2>&1 || true; leased=0; }; true; }
# miss TOOL HINT: queue a tool that could not run (not installed, or its DB is blocked) for the closing "missing tools" row.
miss() { gap+="${gap:+; }$1 ($2)"; }
# stale_db KIND DIR TOOL REFRESH: an offline advisory DB (present, in DIR) older than REVIEW_ADVISORY_MAX_AGE_DAYS (default 7), or of unreadable age,
# cannot show new advisories, so the tool gets a not-checked row naming the age (or "unknown") and the refresh command, never a bare clean pass
# (its findings still print). audit_sweep.py STALE_DB matches both texts.
advmax=${REVIEW_ADVISORY_MAX_AGE_DAYS:-7}
case $advmax in ''|*[!0-9]*) echo "review_checks: REVIEW_ADVISORY_MAX_AGE_DAYS=$advmax is not a whole number of days; using 7" >&2; advmax=7 ;; esac
stale_db() { local a
  a=$(bash "$here/provision_tools.sh" --age "$1" "$2" 2>/dev/null) || { skip "$3" "NOT CHECKED: no local advisory DB of known age (REVIEW_ADVISORY_MAX_AGE_DAYS=$advmax); refresh: $4"; return 0; }
  [ "$a" -gt "$advmax" ] || return 0; skip "$3" "NOT CHECKED: no local advisory DB newer than $advmax days ($a days old, REVIEW_ADVISORY_MAX_AGE_DAYS=$advmax); refresh: $4"; }
have() {
  command -v "$1" >/dev/null || {
    skip "$1" "not installed"; missing+=" $1"
    case "$1" in semgrep) miss "$1" "install: pipx install semgrep" ;; guarddog) miss "$1" "install: pipx install guarddog" ;; tsc) miss "$1" "install: npm install -g typescript" ;; *) miss "$1" "install: brew install $1" ;; esac
    return 1; }
  case "$1" in gitleaks|trufflehog|osv-scanner|semgrep|trivy) lease_take || { skip "$1" "heavy lease full"; return 1; } ;; esac
}
# add TOOL FILE LINE RULE MSG -> one TSV row.
add() { printf '%s\t%s\t%s\t%s\t%s%s\n' "$1" "$2" "$3" "$4" "$5" "${6:+$'\t'$6}" >>"$raw"; } # optional $6: a hidden column (advisory ids of osv-scanner and trivy, the secret hash of gitleaks) the closing step reads and strips
# run_one TOOL CMD... : sets rc; returns 1 on timeout, with a not-run line unless it is semgrep with the p/default pack in its config (sgreg=1: the caller reruns with the bundled rules and reports that).
run_one() {
  local tool=$1 nz=(); shift; rc=0
  local k=${hubtool:-$tool}; [ -z "$only" ] || [ "$k" = "$only" ] || [ "$k" = "$only-history" ] || return 1
  # Scanners leave temporary folders behind (KICS when its time limit ends it, others on ordinary runs): theirs go in this run's folder, which the
  # EXIT trap removes. Not the project's own tests or fuzzers.
  case $tool in tests|fuzz) ;; *) local -x TMPDIR="$td" ;; esac
  # lease full: heavy scanners run at lowest priority and are named in the summary (never take the lease while degraded)
  if [ "$lease" = degraded ]; then case $tool in gitleaks*|trufflehog|osv-scanner|semgrep|trivy|grype|checkov|gosec|govulncheck|staticcheck|codeql) [ "$nice19" != 1 ] || nz=(nice -n 19); case " $dg " in *" $tool "*) ;; *) dg+=" $tool" ;; esac ;; esac; fi
  cur=$tool # kept until the next scanner starts: its rows are complete only once the caller has read all its results; set before $ran gains the name
  [ -n "${hubtool:-}" ] || case " $ran " in *" $tool "*) ;; *) ran+=" $tool" ;; esac # hub tools count as ran only after a good parse
  echo "start $tool $(date +%s)" >>"$td/progress" # the org driver reads this after a kill to name unfinished tools
  tbox ${nz[@]+"${nz[@]}"} "$@" || rc=$?
  echo "done $tool $(date +%s)" >>"$td/progress"
  # degraded single-worker flag (semgrep --jobs 1, trivy --parallel 1) may be unsupported: after a crash retry once without it;
  # a good retry blames the flag, so the summary drops "1 worker" for this tool (--jobs/--parallel after a `--` are file names)
  case "$rc" in 0|124|142) ;; *) case " $w1 " in *" $tool "*)
    local a=(); while [ $# -gt 0 ]; do case "$1 ${2:-}" in "--jobs 1"|"--parallel 1") shift 2 ;; "-- "*) a+=("$@"); break ;; *) a+=("$1"); shift ;; esac; done
    rc=0; tbox ${nz[@]+"${nz[@]}"} "${a[@]}" || rc=$?
    [ "$rc" != 0 ] || w1=${w1/ $tool/} ;; esac ;; esac
  # a timed-out semgrep that still carries the registry pack is not "not run": the caller reruns with the bundled rules alone
  case "$rc" in 124|142) [ "$tool ${sgreg:-0}" = "semgrep 1" ] || skip "$tool" "timeout ${tmo}s"; return 1 ;; esac
  return 0
}
# scan_ok TOOL [OKRC...]: false (with a not-run line) when the last run_one exit code is not 0 or an OKRC (findings), i.e. a crash.
scan_ok() { local t=$1 c; shift; for c in 0 "$@"; do [ "$rc" = "$c" ] && return 0; done; skip "$t" "exit $rc"; return 1; }
# cut_short CAUSE CODE: stop the running scanner, print what finished (the "# report" part below, read from this file) and exit with CODE
# (an empty CODE returns instead: ended, below, is the EXIT trap and exits itself).
cut= cur= ks= # all three set here: a value from the caller's environment must never reach the rm below
cut_short() {
  [ "$BASH_SUBSHELL" = 0 ] || exit "$2" # a $(...) or a pipe part that has just started still holds this trap: only the main shell reports
  trap '' HUP INT TERM
  exec 1>&3 2>&4; [ -z "$ld" ] || exec 2>>"$ld/leads.log"; cd "$root" || true # the signal may arrive inside a redirected block, or in one that works in another folder
  cut=$1
  local tp i=0 IFS=$' \t\n' # the signal may arrive in a "while IFS=... read": that IFS would hold here too and keep the lists below in one piece
  for tp in $(jobs -p); do
    kill -TERM "$tp" 2>/dev/null || true
    while [ $((i += 1)) -le 30 ] && kill -0 "$tp" 2>/dev/null; do sleep 0.1; done
    kill -KILL -- "-$tp" 2>/dev/null || true; kill -KILL "$tp" 2>/dev/null || true
  done
  lease_drop; rm -f "${ks:-}" # an SBOM copy that no line has named yet
  local r t late= # r and t: the report below sets both, and ended keeps the exit code in its own r
  [ -z "$cur" ] || { ran=" $ran "; ran=${ran/ $cur / }; }
  for t in $(bash "$here/${0##*/}" --list-tools) $([ "$tests" = 0 ] || echo tests); do case " $ran $failed $missing $cur " in *" $t "*) ;; *) grep -q "^done $t " "$td/progress" 2>/dev/null || late+=" $t" ;; esac; done
  t="run cut short by $cut, results are incomplete; stopped at (some of its rows may be missing): ${cur:-none}; not run (some may not apply to this repository):${late:- none}"
  echo "review_checks: $t" >&2
  add review_checks "" 0 not-checked "$t"
  nr="${cur:+$cur (run cut short by $cut), }all later scanners (run cut short by $cut)${nr:+, $nr}" # the closing NOT RUN line must not say "none"
  unset REVIEW_EXPLOIT_RANK
  eval "$(sed -n '/^# report: /,$p' "$here/${0##*/}")"
  [ -z "$2" ] || { [ -z "$ld" ] || echo "review_checks: SCAN STOPPED before its end (cut short by $1): the result is incomplete" >&4; exit "$2"; }
}
# The copies of stdout and stderr are for cut_short alone. git can start its file monitor, which stays: with a copy it would keep a caller's pipe open.
# In a subshell, because `command git 3>&-` makes bash itself put a copy at 10 or above, which git inherits.
(: 3>&1) 2>/dev/null || exec >/dev/null; (: 4>&2) || exec 2>/dev/null # a caller may have closed one: the copy would end the run
exec 3>&1 4>&2
git() (exec 3>&- 4>&-; exec git "$@")
trap 'cut_short SIGHUP 129' HUP; trap 'cut_short SIGINT 130' INT; trap 'cut_short SIGTERM 143' TERM
# Only the last line of this script counts as success: a set -e or set -u abort gets here too, and bash 3.2 then exits 0 after set -u.
done_=0 rp= # rp: the report has started, so it must not be run a second time
ended() {
  local r=$?
  set +eu; trap '' HUP INT TERM; trap 'rm -rf "$td"; trap - PIPE; kill -PIPE $$' PIPE # the reader may be gone: the folder still goes
  if [ "$done_" != 1 ]; then
    [ "$r" != 0 ] || r=1
    [ -z "$ld" ] || { tail -n5 "$ld/leads.log" >&4; echo "review_checks: rows and messages of the run: $ld" >&4; } # before cut_short: the error is last in the log now
    [ -n "$cut$rp" ] || cut_short "an early exit" ""
    echo "review_checks: SCAN STOPPED before its end (exit $r): the result is incomplete" >&4
  fi
  rm -rf "$td"; exit "$r"
}
trap ended EXIT
# --short: from here on messages go to a file (not earlier: a break in the set-up part must reach the screen).
[ -z "$person" ] || echo "review_checks: running the checks; this can take minutes. The result follows." >&2
if [ "$short" = 1 ] || [ -n "$person" ]; then ld=$(mktemp -d "${TMPDIR:-/tmp}/review-leads.XXXXXX"); ld=$(cd "$ld" && pwd); exec 2>"$ld/leads.log"; fi

# Findings parsed from $out by a sed script (TSV columns) land via `add`.
sh_files=$(changed '\.(sh|bash)$')
if [ -n "$sh_files" ]; then
  wiredx+=" shellcheck"
  if have shellcheck; then
    while IFS= read -r f; do
      run_one shellcheck shellcheck -f gcc "./$f" || continue
      scan_ok shellcheck 1 || continue
      sed -nE 's/^.*:([0-9]+):[0-9]+: [a-z]+: (.*) \[(SC[0-9]+)\]$/\1\t\3\t\2/p' "$out" |
        while IFS=$'\t' read -r l r m; do add shellcheck "$f" "$l" "$r" "$m"; done
    done <<<"$sh_files"
  fi
  while IFS= read -r f; do
    run_one bash-n bash -n "./$f" || continue
    [ "$rc" = 0 ] || add bash-n "$f" "$(sed -nE 's/.*line ([0-9]+):.*/\1/p' "$out" | head -n1)" syntax "$(head -n1 "$out")"
  done <<<"$sh_files"
  # Built-in, no tool to install: multi-write producer piped into grep -q/-m/head in a condition under pipefail (pipefail_sigpipe.py). Rows: tool pipefail-sigpipe, rule pipefail-sigpipe|not-checked. Cheap, so unleased; leads.
  if [ ! -f "$here/pipefail_sigpipe.py" ]; then skip pipefail-sigpipe "pipefail_sigpipe.py missing"
  else
    psok=0; run_one pipefail-sigpipe sh -c 'python3 -I "$1" 2>/dev/null' _ "$here/pipefail_sigpipe.py" <<<"$sh_files" && scan_ok pipefail-sigpipe && psok=1
    if [ "$psok" = 1 ] || [ "$rc" = 124 ] || [ "$rc" = 142 ]; then while IFS=$'\t' read -r f l r m; do if [ -n "$m" ]; then add pipefail-sigpipe "$f" "$l" "$r" "$m"; fi; done <"$out"; fi
  fi
fi

py_files=$(changed '\.py$')
if [ -n "$py_files" ]; then
  if have python3; then
    while IFS= read -r f; do
      run_one py_compile python3 -I -c 'import sys;compile(open(sys.argv[1],"rb").read(),sys.argv[1],"exec")' "./$f" || continue
      [ "$rc" = 0 ] || add py_compile "$f" "$(sed -nE 's/.*[(,] ?line ([0-9]+).*/\1/p' "$out" | head -n1)" SyntaxError "$(tail -n1 "$out")"
    done <<<"$py_files"
  fi
  lint=()
  if command -v ruff >/dev/null; then lint=(ruff check --output-format concise --no-cache) ln=ruff
  elif command -v pyflakes >/dev/null; then lint=(pyflakes) ln=pyflakes
  # the cwd entry ('') leaves sys.path before the import, so a repo pyflakes.py cannot shadow the linter; site-packages stay. Unlike -P, works before Python 3.11.
  elif pf=(python3 -c 'import sys; sys.path[:] = [p for p in sys.path if p]; from pyflakes.api import main; main(prog="pyflakes")') && "${pf[@]}" --version >/dev/null 2>&1; then lint=("${pf[@]}") ln=pyflakes
  else skip "ruff/pyflakes" "not installed"; ln=; fi
  wiredx+=" ${ln:-ruff/pyflakes}"
  if [ -n "$ln" ]; then
    while IFS= read -r f; do
      run_one "$ln" "${lint[@]}" "./$f" || continue
      scan_ok "$ln" 1 || continue
      sed -nE 's/^.*:([0-9]+):[0-9]+:? ([A-Z]+[0-9]+ )?(.*)$/\1\t\2\t\3/p' "$out" |
        while IFS=$'\t' read -r l r m; do add "$ln" "$f" "$l" "${r% }" "$m"; done
    done <<<"$py_files"
  fi
fi

js_files=$(changed '\.(js|mjs|cjs)$')
if [ -n "$js_files" ] && have node; then
  jsx=()
  while IFS= read -r f; do
    run_one node-check node --check "./$f" || continue
    if [ "$rc" != 0 ]; then
      # JSX or markup in a .js file: node cannot parse it, so it is unchecked here, not a SyntaxError
      if grep -q "Unexpected token '<'" "$out" && grep -qE '</|/>' "$f"; then jsx+=("$f")
      else add node-check "$f" "$(sed -nE 's/^.*:([0-9]+)$/\1/p' "$out" | head -n1)" SyntaxError "$(grep -m1 'Error' "$out" || head -n1 "$out")"; fi
    fi
  done <<<"$js_files"
  if [ "${#jsx[@]}" -gt 0 ]; then
    first=$(printf '%s, ' "${jsx[@]:0:3}"); first=${first%, }
    add node-check "${jsx[0]}" 1 not-checked "${#jsx[@]} .js files hold JSX or markup that node --check cannot parse (first 3: $first); a JSX-aware linter or the project build judges them"
  fi
fi

# tsc: PATH first, else $PWD or the git toplevel's node_modules/.bin/tsc (never a parent above it: that is an unrelated binary).
# A repo-local tsc is project code (plugins, tsconfig), same class as REVIEW_TEST_CMD: it runs only when REVIEW_TEST_CMD is set.
tscbin=tsc
if ! command -v tsc >/dev/null; then
  top=$(git -C "$PWD" rev-parse --show-toplevel 2>/dev/null)
  for d in "$PWD" "$top"; do [ -n "$d" ] && [ -x "$d/node_modules/.bin/tsc" ] && { tscbin=$d/node_modules/.bin/tsc; break; }; done
  if [ "$tscbin" != tsc ] && [ -z "${REVIEW_TEST_CMD:-}" ] && [ -n "$(changed '\.(ts|tsx)$')" ] && [ -f tsconfig.json ]; then
    skip tsc "repo-local tsc not run (set REVIEW_TEST_CMD to run it: it executes project code)"; tscbin=
  fi
fi
if [ -n "$(changed '\.(ts|tsx)$')" ] && [ -f tsconfig.json ] && [ -n "$tscbin" ] && have "$tscbin"; then
  if [ ! -d node_modules ] && [ ! -d "$(git rev-parse --show-toplevel)/node_modules" ] && grep -qE '"(devD|d)ependencies"' package.json 2>/dev/null; then
    skip tsc "the npm packages are not installed, and without them its errors say little; ask the user before installing them: an install contacts the servers that the project names and can run its code"
  elif run_one tsc "$tscbin" --noEmit -p tsconfig.json && scan_ok tsc 1 2; then
    sed -nE 's/^(.*)\(([0-9]+),[0-9]+\): error (TS[0-9]+): (.*)$/\1\t\2\t\3\t\4/p' "$out" |
      while IFS=$'\t' read -r f l r m; do add tsc "$f" "$l" "$r" "$m"; done
  fi
fi

# A Go build cache that cannot be written (an agent's sandbox) leaves the Go tools with nothing read: they then get one in this run's folder, else the user's stays.
if [ -f go.mod ] && have go; then
  gc=$(cd "$td" && tlim go env GOCACHE 2>/dev/null) && [ "${gc#/}" != "$gc" ] && mkdir -p "$gc" 2>/dev/null && [ -w "$gc" ] || export GOCACHE="$td/gocache" STATICCHECK_CACHE="$td/staticcheck"
fi

if [ -n "$(changed '\.go$')" ] && [ -f go.mod ] && have go; then
  # go vet exits 1 for findings, type errors and a package it cannot load; only go list tells the last apart, and then nothing was checked
  # go vet may fetch modules, on purpose: gosec, staticcheck and govulncheck read the cache it fills. REVIEW_OFFLINE=1 already stops it.
  if run_one go-vet go vet ./... && scan_ok go-vet 1; then
    if [ "$rc" = 1 ] && ! tlim env GOPROXY=off GOTOOLCHAIN=local go list -deps ./... >/dev/null 2>&1; then skip go-vet "a package could not be loaded, so nothing was checked"; else
    sed -nE 's/^([^#[:space:]][^:]*\.go):([0-9]+):[0-9]+: (.*)$/\1\t\2\t\3/p' "$out" |
      while IFS=$'\t' read -r f l m; do add go-vet "$f" "$l" vet "$m"; done
    fi
  fi
fi

# stdin with comments and end commas taken out, for the jq step. Prints nothing (so the row stays) on a byte order mark, an unclosed
# comment or string, or without python3. A comma is dropped only when it follows a value and stands before } or ].
jsonc_plain() {
  python3 -I -c '
import re, sys
s = sys.stdin.buffer.read().decode("latin-1")
if s.startswith("\xef\xbb\xbf"): sys.exit(1)
tok = re.findall(r"""("(?:\\.|[^"\\\r\n])*"|//[^\r\n]*|/\*(?s:.*?)\*/|/\*|"|\s+|[{}\[\]:,]|[^\s{}\[\]:,"/]+|/)""", s)
if "/*" in tok or "\x22" in tok: sys.exit(1)
tok = [" " if t.startswith(("//", "/*")) else t for t in tok]
sig = [i for i, t in enumerate(tok) if not t.isspace()]
drop = {i for a, i, b in zip(sig, sig[1:], sig[2:]) if tok[i] == "," and tok[a] not in ("{", "[", ",", ":") and tok[b] in ("}", "]")}
sys.stdout.buffer.write("".join(t for i, t in enumerate(tok) if i not in drop).encode("latin-1"))
'
}

json_files=$(changed '\.json$')
if [ -n "$json_files" ] && have jq; then
  jl=$json_files
  if [ "$bt" = 1 ] && command -v python3 >/dev/null; then # batch: python flags the files that may be invalid; jq stays the judge (same rows and messages) and runs only on those
    cur=jq; case " $ran " in *" jq "*) ;; *) ran+=" jq" ;; esac
    jl=$(printf '%s\n' "$json_files" | python3 -I -c '
import sys, json
def strict(c): raise ValueError(c)  # NaN/Infinity: jq may accept them, so be stricter than jq and let jq judge
for f in filter(None, sys.stdin.read().split("\n")):
    try:
        d = open("./" + f, "rb").read()
        if d.startswith(b"\xef\xbb\xbf"): print(f); continue  # BOM: strict parsers differ, jq judges
        if d.strip(): json.loads(d.decode("utf-8"), parse_constant=strict)
    except Exception: print(f)') || jl=$json_files
  fi
  while IFS= read -r f; do # sample folders too: jq only parses, it runs nothing
    [ -n "$f" ] || continue
    run_one jq jq empty "./$f" || continue
    [ "$rc" != 0 ] || continue
    # These files are JSON with comments by design: no row when one value is left after taking out comments and end commas.
    case "/$f" in */.vscode/*) jc=1 ;; *) case "${f##*/}" in tsconfig*.json | jsconfig*.json | devcontainer.json | .devcontainer.json) jc=1 ;; *) jc=0 ;; esac ;; esac
    if [ "$jc" = 1 ] && jsonc_plain <"./$f" 2>/dev/null | jq -es 'length == 1' >/dev/null 2>&1; then continue; fi
    add jq "$f" "$(sed -nE 's/.*line ([0-9]+).*/\1/p' "$out" | head -n1)" invalid-json "$(head -n1 "$out")"
  done <<<"$jl"
fi

# Hygiene tier: low-value rows (trivy LOW, hadolint info/style, checkov ids in HYG below, a test file's assert, import order) leave the findings unless --hygiene; sjson counts them in $td/hyg.
export REVIEW_HYGIENE_SHOW=$hyg HYG_COUNT="$td/hyg" REVIEW_FILES="$td/files" REVIEW_IS_FULL=$full
# Scanner JSON (file $2, may have log lines before the JSON, which starts a line) of kind $1 -> TSV: file, line, rule, message.
# Fails closed: missing, empty or malformed JSON exits non-zero instead of reading as "no findings".
sjson() {
  HERE="$here" python3 -I - "$1" "$2" <<'PY'
import collections, hashlib, json, os, pathlib, re, sys
kind = sys.argv[1]
show_hyg = os.environ.get("REVIEW_HYGIENE_SHOW") == "1"
HYG = {"CKV_DOCKER_2", "CKV_AWS_23", "CKV_AWS_126", "CKV_AWS_135", "KSV-0125", "KSV0125", "KSV125", "AVD-KSV-0125"}  # checkov has no severity in this output: HEALTHCHECK, SG description, detailed monitoring, EBS optimized; trivy KSV-0125 (trusted registries) means nothing until a registry list is configured
hidden = 0
HYGO = {"G104", "G301"} if os.environ.get("REVIEW_IS_FULL") == "1" else set()  # gosec in a whole-project scan: unhandled errors and folder modes are counted on the hygiene line, --hygiene shows them (none of 545 such rows in eight projects was useful)
def keyline(path, start, end, words, skip=(), yaml=False):
    """Line of the first word (a key or value the scanner named) near a flagged span, else start. Scanners anchor on the container or resource start, not the offending key.
    YAML: search the enclosing --- document (span start onward, then the doc head); HCL and Dockerfile: only the span. Unreadable file or no hit: start."""
    try: ls = open(path, encoding="utf-8", errors="replace").read().split("\n")
    except OSError: return start
    if not start or start > len(ls): return start
    lo, hi = start - 1, max(end or start, start)
    if yaml:
        sep = lambda i: ls[i].startswith("---")
        a = next((i + 1 for i in range(lo, -1, -1) if sep(i)), 0)
        z = next((i for i in range(lo + 1, len(ls)) if sep(i)), len(ls))
        order = list(range(lo, z)) + list(range(a, lo))
    else: order = list(range(lo, min(hi, len(ls))))
    for w in words:
        if w in skip or not w: continue
        r = re.compile(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])")
        for i in order:
            if r.search(ls[i]): return i + 1
    return start
def nf(f):  # scanners echo the path they were given ("./.github/..."); rows must carry the changed-file form
    return os.path.normpath(f) if f else f
sys.dont_write_bytecode = True; sys.path.insert(0, os.environ["HERE"])
try: from dep_risk import apart, redact  # redact: before any [:N] cut below
except ImportError: apart, redact = lambda *a: "", lambda s: s  # the closing step then withholds every text that could hold a sign-in
cl = lambda s: "".join(c if c.isprintable() else "?" for c in redact(str(s))) or "?"  # a package or file can be named with a \r: it would split the row and the closing summary drops it, so control characters become "?", never vanish
gap = None  # text of the not-checked row of a half-read scan; the rows then come with exit 3
try: CH = set(open(os.environ.get("REVIEW_FILES", ""), encoding="utf-8", errors="replace").read().split("\n"))  # the files under review
except OSError: CH = set()
def why(texts):
    """What kept a Go package from loading, in fixed words: the tool's own text can quote a literal of the source."""
    K = (("no file for this system (build tag or cgo off)", r"build constraints exclude|\bcgo\b"), ("embedded file missing", r"no matching files found"),
         ("module missing", r"could not import|cannot find module|module lookup disabled|no required module|missing go\.sum|updates to go\.mod"))
    c = collections.Counter(next((n for n, q in K if re.search(q, str(t))), "type or other error") for t in texts)
    return "Reasons: " + ", ".join(f"{n} x{c[n]}" for n in sorted(c)) + ". " if c else ""
GOFIX = "If a module is missing, ask the user before downloading: that sends the module names in go.mod to a public server, can contact servers that go.mod names and can change go.mod. Embed, cgo and type errors stay until those files build."
def part(unread, has_rows, tail, lead=""):
    """What a scanner's own report says it did not read (a path per error, None when it names none). With rows: one not-checked row and exit 3.
    Without rows: print that text and exit 4. Changed files come first. The scanner's own error text is never printed: it can quote a literal of the source."""
    global gap
    named = {os.path.relpath(x) for x in unread if isinstance(x, str) and x}; loose = sum(not (isinstance(x, str) and x) for x in unread)
    u = sorted(named, key=lambda x: (x not in CH, x))
    gap = (f"{lead}{kind} could not fully read {len(u)} file(s), {sum(x in CH for x in u)} of them in this review"
           + (f"; {loose} more error(s) name no file, so any file may be affected" if loose else "")
           + f". {tail} Files: {', '.join(cl(x) for x in u[:20]) or 'none named'}" + (f" and {len(u) - 20} more" if len(u) > 20 else ""))
    if not has_rows: print(gap); sys.exit(4)
def cw(c, sv=None):  # " [CWE-n, severity]" from a scanner's own metadata (bandit issue_cwe + issue_severity, gosec cwe + severity, semgrep metadata.cwe + extra.severity); the cross-tool merge in the closing step reads it and keeps the highest severity. No CWE metadata, no tag.
    c = c[0] if isinstance(c, list) and c else c
    m = re.search(r"\d+", str(c.get("id") if isinstance(c, dict) else c))
    return f" [CWE-{m[0]}{', ' + cl(sv).lower() if sv else ''}]" if m else ""
def dsev(*xs):  # dependency-CVE severity from the tool's own field(s): the first that maps to critical|high|medium|low wins, else "unrated" (never a guess; "UNKNOWN", "info" and junk fall through). A number is a CVSS score (osv group max_severity) banded 9.0 critical / 7.0 high / 4.0 medium / 0.1 low (0 or above 10: not rated). Two remaps: "moderate" (GitHub/osv/npm name) -> medium, "negligible" (grype's lowest band) -> low
    for x in xs:
        try: x = float(x); x = ("critical" if x >= 9 else "high" if x >= 7 else "medium" if x >= 4 else "low") if 0 < x <= 10 else ""
        except (TypeError, ValueError): x = str(x or "").lower()
        x = {"moderate": "medium", "negligible": "low"}.get(x, x)
        if x in ("critical", "high", "medium", "low"): return x
    return "unrated"
UU = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
LOCK = re.compile(r"(^|/)([^/]*\.lock|package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|go\.sum|[^/]*manifest[^/]*\.json)$", re.I)
def lf(rule, f, n, sec=""):
    """Reason a secret-scanner row is probably not a credential, else "". A demotion hint only, never a drop: the row stays and its message
    ends "[likely-fixture: reason]". Judged from the matched source line plus gitleaks' Secret; the value is read to classify and is never printed."""
    r = str(rule).lower()
    try: ln = open(f, errors="replace").read().split("\n")[n - 1] if n >= 1 else ""
    except (OSError, IndexError, TypeError): ln = ""
    ln += " " + sec  # gitleaks: its matched value joins the line, so a rule judges the value even where the file moved
    if re.search(r"jdbc|postgres|mongo|uri|basic auth", r):  # (detect-secrets "Basic Auth Credentials" too) every password on the line must be a literal placeholder; the host never decides
        ps = re.findall(r"//[^:/@\s\"']+:([^@\s\"']*)@", ln) or re.findall(r"password=([^&\s\"']+)", ln, re.I)
        if "basic auth" in r:  # detect-secrets flags the line, not the value: any other credential-shaped token (Basic/Bearer value, token=, Authorization:, password=) must be a placeholder too
            ps += [g for m in re.finditer(r"(?i)\b(?:basic|bearer)\s+([\w+/=.~-]+)|(?:token|api[_-]?key|secret|passw(?:or)?d)[\"']?\s*[=:]\s*[\"']?([^\s\"'&@,;]+)|authorization[\"']?\s*[=:]\s*[\"']?(?:\w+\s+)?([^\s\"',;]+)", ln) for g in m.groups() if g]
        if ps and all(re.fullmatch(r"pass(word|wd)?|example|changeme|secret|x{3,}|<[^>]*>|\$\{[^}]*\}", p, re.I) for p in ps): return "placeholder password"
    elif "circle" in r or "generic" in r:
        if LOCK.search(f) and re.search(r"integrity|checksum|hash|sha\d+|[0-9a-f]{40,}", ln, re.I): return "content hash in a lockfile or manifest"
    elif "hubspot" in r:
        if re.search(r"\w*_id[\"']?\s*[:=]\s*[\"']?" + UU + r"(?![\w-])", ln, re.I): return "a UUID in an id field, not a HubSpot key"
    elif "cloudflare" in r:
        if re.fullmatch(r"\s*(- )?uses:\s*[\w./-]+@[0-9a-f]{40}\s*(#.*)?\s*", ln): return "a 40-hex action SHA after @ in a uses: line"
    elif r in ("linkedin-client-id", "linkedin-client-secret"):
        if re.fullmatch(r"[A-Za-z_]*[Ll]inked[Ii]n[A-Za-z_]*", sec) and re.search(r"[a-z][A-Z]|_", sec): return "an identifier name, not credential-shaped"
    return ""
t = open(sys.argv[2], encoding="utf-8", errors="replace").read()
# The JSON starts a line. A log line before it can hold a bracket of its own (zizmor logs each audited path: x/[]/action.yml, and "[]" would read as no findings).
if kind == "cppcheck":  # XML, not JSON: <results version="2"><cppcheck/><errors><error id severity msg><location file line/></error></errors></results>; the tool writes it to stderr, which the runner merges. Anything else is damaged output
    import xml.etree.ElementTree as ET
    try: root = ET.fromstring(t[t.index("<?xml"):] if "<?xml" in t else t[t.index("<results"):])
    except Exception: sys.exit("sjson: cppcheck output is not XML")
    es = root.find("errors") if root.tag == "results" else None
    if es is None or not all(e.get("id") and e.get("severity") for e in es.findall("error")): sys.exit("sjson: cppcheck output has no results/errors list")
    for e in es.findall("error"):
        if e.get("severity") == "information": continue  # missingInclude and similar notes, not findings
        ls = e.findall("location")
        if not ls or not ls[0].get("file") or not (ls[0].get("line") or "").isdigit(): sys.exit("sjson: cppcheck finding has no file and line")
        print("\t".join((nf(ls[0].get("file")), ls[0].get("line"), cl(e.get("id")), cl(f"{e.get('severity')}: {e.get('msg', '')}")[:200])))
    sys.exit(0)
m = re.search(r"^\{" if kind in ("cargo-audit", "cargo-deny", "mobsfscan", "njsscan", "detect-secrets", "sobelow", "flawfinder", "devskim", "tfsec", "ansible-lint", "pmd", "solhint", "slither", "skillspector") else r"^\[\s*[\{\]]" if kind == "psalm" else r"^[\[{]", t, re.M)  # cargo-audit, cargo-deny and mobsfscan, njsscan and detect-secrets: stderr log lines can start with "[", the report is an object; psalm: the report is a list, so "[" must be followed by an issue or "]" (a "[INFO] ..." log line is skipped)
okl = kind == "cargo-deny" and re.search(r"^(advisories|bans|licenses|sources) ok\b", t, re.M)  # a clean cargo-deny run prints only its text summary
if not m and not okl and not (kind == "staticcheck" and not t.strip()):  # staticcheck prints nothing when clean (the shell tells that exit 0 from an exit 1 crash)
    sys.exit("sjson: no JSON in scanner output")
s, dec = (t[m.start():] if m else ""), json.JSONDecoder()
d, i = dec.raw_decode(s) if m else (None, 0)
if kind == "cargo-deny":  # JSON objects are the lines that start with "{"; the text summary and stray log lines are skipped, but a "{" line that does not parse fails closed
    d = [json.loads(l) for l in t.splitlines() if l.startswith("{")]
if kind in ("govulncheck", "staticcheck"):  # a stream of JSON objects (govulncheck: config, progress, osv, finding; staticcheck: one per diagnostic), not one document; a stray line inside it fails closed as unparseable
    d = [d] if m else []
    while s[i:].strip():
        i += len(s[i:]) - len(s[i:].lstrip())
        o, i = dec.raw_decode(s, i)
        d.append(o)
# Wrong-shape JSON must not read as clean: gitleaks is a list, semgrep and osv an object with a "results" list.
if kind == "gitleaks":
    if not isinstance(d, list):
        sys.exit("sjson: gitleaks report is not a list")
elif kind.startswith("trivy"):
    if not isinstance(d, dict):
        sys.exit("sjson: trivy output is not an object")
elif kind == "audit":  # npm audit (vulnerabilities), pnpm audit (advisories), pip-audit (dependencies)
    if not isinstance(d, dict) or not any(isinstance(d.get(k), (dict, list)) for k in ("vulnerabilities", "advisories", "dependencies")):
        sys.exit("sjson: audit output has no vulnerabilities, advisories or dependencies")
elif kind in ("zizmor", "hadolint", "actionlint", "ruff-security"):
    if not isinstance(d, list):
        sys.exit(f"sjson: {kind} output is not a list")
elif kind == "scorecard":
    if not isinstance(d, dict) or not isinstance(d.get("checks"), list):
        sys.exit("sjson: scorecard output has no checks list")
    for c in d["checks"]:
        if not (isinstance(c, dict) and isinstance(c.get("name"), str) and isinstance(c.get("score"), int) and not isinstance(c.get("score"), bool)):
            sys.exit("sjson: scorecard check entry is not {name: str, score: int}")
    if not any(c["score"] >= 0 for c in d["checks"]):  # scorecard exits 0 on internal error with every score -1: nothing was checked
        sys.exit("sjson: scorecard concluded no check")
elif kind in ("gosec", "grype"):
    k = "Issues" if kind == "gosec" else "matches"
    if not isinstance(d, dict) or not (isinstance(d.get(k), list) or (kind == "gosec" and k in d and d[k] is None)):
        sys.exit(f"sjson: {kind} output has no {k} list")
    if kind == "gosec":  # -no-fail hides load errors, and a file behind a build tag, for another system or with cgo off is not even an error: only the log lists the files read
        try: log = open(os.environ.get("GOSEC_LOG", ""), encoding="utf-8", errors="replace").read()
        except OSError: log = ""
        errs = d.get("Golang errors") or {}; texts = [str(e.get("error")) for v in errs.values() for e in v]; none = (d.get("Stats") or {}).get("files") == 0
        seen = {os.path.realpath(x) for x in re.findall(r"Checking file: (.+)", log)}
        ill = re.findall(r"(?:Error building the SSA representation of the package |Panic when running SSA analyzer on package: |Error running analyzer )(\w+)", log)  # a line per package: these rules skipped it
        # a changed file gosec never read; not on --full, where nearly every project has some
        missed = [f for f in CH if f.endswith(".go") and not f.endswith("_test.go") and os.path.realpath(f) not in seen] if seen and os.environ.get("REVIEW_IS_FULL") != "1" else []
        if errs or none or ill or missed:
            part([k for k in errs if k] + [m for t in texts for m in re.findall(r"exclude all Go files in (.+)", t)] + missed or [None] * bool(errs),
                 not none and (bool(d.get("Issues")) or bool(seen) and not errs),
                 why(texts) + "Its taint and overflow rules (G115, G407, G602, G7xx) skip a package with a load error and every package that imports it"
                 + (f": {len(ill)} package(s) here ({', '.join(cl(x) for x in sorted(set(ill))[:20])})" if ill else "") + ". " + GOFIX,
                 "gosec read no Go file (all behind a build tag). " if none else "")
elif kind == "kube-linter":  # Reports is a list, or null when clean
    if not isinstance(d, dict) or "Reports" not in d or not (d["Reports"] is None or isinstance(d["Reports"], list)):
        sys.exit("sjson: kube-linter output has no Reports list")
elif kind == "kube-score":  # a list of scored objects, each with a checks list, or null for an object with no checks (json_v2/api.go: a nil slice marshals to null); a bare top-level null never matches the JSON start above
    if not isinstance(d, list) or not d or not all(isinstance(x, dict) and (x.get("checks") is None or isinstance(x["checks"], list)) for x in d):
        sys.exit("sjson: kube-score output is not a non-empty list of scored objects")
elif kind == "kubescape":  # a posture report: results (per resource, with controls) and resources (resourceID -> source path)
    if not isinstance(d, dict) or not isinstance(d.get("results"), list) or not isinstance(d.get("resources"), list):
        sys.exit("sjson: kubescape output has no results and resources lists")
elif kind == "retire":  # version, start, data, messages, errors (reporters/json.ts): a non-empty errors list means files were not scanned
    if not isinstance(d, dict) or not isinstance(d.get("data"), list) or d.get("errors") or not all(isinstance(x, dict) for x in d["data"]):
        sys.exit("sjson: retire output has no data list or reported errors")
elif kind == "staticcheck":  # each diagnostic: code, severity (may be absent), location{file,line,column}, message (lintcmd/format.go)
    if not all(isinstance(x, dict) and isinstance(x.get("code"), str) and isinstance(x.get("location"), dict) and "message" in x for x in d):
        sys.exit("sjson: staticcheck output is not a stream of diagnostics")
    ce = [x for x in d if x["code"] == "compile"]  # a package failed to load or type-check: not findings, and the scan is never clean
    if ce:
        d = [x for x in d if x["code"] != "compile"]
        part([x["location"].get("file") or (re.findall(r"(?m)^(\S+\.go):\d+", str(x["message"])) or [None])[0] for x in ce], bool(d),
             why(x["message"] for x in ce) + "Every package that imports one of them was not checked either. " + GOFIX)
elif kind == "cargo-deny":  # every line is an object with a type; at least one, so empty output never reads as clean
    if not (d or okl) or not all(isinstance(x, dict) and isinstance(x.get("type"), str) for x in d):
        sys.exit("sjson: cargo-deny output is not a stream of typed JSON objects")
elif kind == "cargo-audit":  # a report object: vulnerabilities{found, count, list}
    v = d.get("vulnerabilities") if isinstance(d, dict) else None
    if not isinstance(v, dict) or not isinstance(v.get("list"), list) or not all(isinstance(x, dict) and isinstance(x.get("advisory"), dict) and isinstance(x.get("package"), dict) for x in v["list"]):
        sys.exit("sjson: cargo-audit output has no vulnerabilities list")
    if v.get("count") != len(v["list"]) or v.get("found") is not bool(v["list"]):  # found/count must agree with the list, else the report is not trusted
        sys.exit("sjson: cargo-audit found/count disagrees with its vulnerabilities list")
elif kind == "tflint":  # {issues, errors}: any error leaves the module unlinted
    if not isinstance(d, dict) or not isinstance(d.get("issues"), list) or not isinstance(d.get("errors"), list):
        sys.exit("sjson: tflint output has no issues and errors lists")
    if d["errors"]:
        sys.exit("sjson: tflint reported errors")
elif kind == "bundler-audit":  # {version, created_at, results: [{type: unpatched_gem, gem: {name, version}, advisory: {id, title, criticality}} | {type: insecure_source, source}]} (Report#to_h, Results::*#to_h)
    if not isinstance(d, dict) or not isinstance(d.get("results"), list) or not all(isinstance(x, dict) and (x.get("type") == "insecure_source" and x.get("source") or x.get("type") == "unpatched_gem" and isinstance(x.get("gem"), dict) and isinstance(x.get("advisory"), dict) and x["advisory"].get("id")) for x in d["results"]):
        sys.exit("sjson: bundler-audit output has no results list of known shape")
elif kind == "cfn-lint":  # a list of matches (JsonFormatter): Rule.Id, Level, Location.Start.LineNumber, Filename, Message
    if not isinstance(d, list) or not all(isinstance(x, dict) and isinstance(x.get("Rule"), dict) and x["Rule"].get("Id") and isinstance(x.get("Level"), str) and x.get("Filename") and isinstance(((x.get("Location") or {}).get("Start") or {}).get("LineNumber"), int) for x in d):
        sys.exit("sjson: cfn-lint output is not a list of matches with rule, level, file and line")
elif kind == "rubocop":  # {metadata, files: [{path, offenses: [{severity, message, cop_name, location: {start_line}}]}], summary: {offense_count, inspected_file_count}} (formatters page); counts must agree with the lists
    if not isinstance(d, dict) or not isinstance(d.get("files"), list) or not isinstance(d.get("summary"), dict) or not all(isinstance(x, dict) and x.get("path") and isinstance(x.get("offenses"), list) and all(isinstance(o, dict) and o.get("cop_name") and isinstance(o.get("severity"), str) and isinstance((o.get("location") or {}).get("start_line"), int) for o in x["offenses"]) for x in d["files"]):
        sys.exit("sjson: rubocop output has no files list of known shape")
    if d["summary"].get("offense_count") != sum(len(x["offenses"]) for x in d["files"]) or d["summary"].get("inspected_file_count") != len(d["files"]):
        sys.exit("sjson: rubocop summary disagrees with its files list")
    if any(o["severity"] in ("error", "fatal") and not o["cop_name"].startswith("Security/") for x in d["files"] for o in x["offenses"]):  # Lint/Syntax (fatal) means the file did not parse: its Security cops never ran
        sys.exit("sjson: rubocop reported an error or fatal offense (a file may not have parsed)")
elif kind == "brakeman":
    if not isinstance(d, dict) or not isinstance(d.get("warnings"), list):
        sys.exit("sjson: brakeman output has no warnings list")
    if d.get("errors"):  # scan errors leave files unanalysed: --no-exit-on-error hides them
        sys.exit("sjson: brakeman reported scan errors")
elif kind == "mobsfscan":  # {results: {rule id: {metadata, files}}, errors}; any error leaves files unanalysed
    if not isinstance(d, dict) or not isinstance(d.get("results"), dict) or not all(isinstance(r, dict) for r in d["results"].values()):
        sys.exit("sjson: mobsfscan output has no results object")
    if d.get("errors"):
        sys.exit("sjson: mobsfscan reported errors")
elif kind == "njsscan":  # {nodejs: {rule id: {metadata, files}}, templates: {same}, errors}; any error leaves files unanalysed
    if not isinstance(d, dict) or not all(isinstance(d.get(k), dict) and all(isinstance(r, dict) for r in d[k].values()) for k in ("nodejs", "templates")) or "errors" not in d:
        sys.exit("sjson: njsscan output has no nodejs and templates objects")
    if d["errors"]:
        sys.exit("sjson: njsscan reported errors")
elif kind == "detect-secrets":  # {results: {file: [{type, filename, hashed_secret, is_verified, line_number}]}}
    if not isinstance(d, dict) or not isinstance(d.get("results"), dict) or not all(isinstance(v, list) and all(isinstance(x, dict) and x.get("type") for x in v) for v in d["results"].values()):
        sys.exit("sjson: detect-secrets output has no results object")
elif kind == "sobelow":  # {findings: {high_confidence, medium_confidence, low_confidence: [{type, file, line}]}, total_findings}; a count that disagrees with the lists is a damaged report
    fs = d.get("findings") if isinstance(d, dict) else None
    if not isinstance(fs, dict) or not all(isinstance(fs.get(k), list) and all(isinstance(x, dict) and x.get("type") and x.get("file") for x in fs[k]) for k in ("high_confidence", "medium_confidence", "low_confidence")) or d.get("total_findings") != sum(len(v) for v in fs.values()):
        sys.exit("sjson: sobelow output has no consistent findings lists")
elif kind == "psalm":  # a list of issue objects, each with a file and a line
    if not isinstance(d, list) or not all(isinstance(x, dict) and x.get("file_name") and isinstance(x.get("line_from"), int) for x in d):
        sys.exit("sjson: psalm output is not a list of issues")
elif kind == "eslint-security":  # a list of {filePath, messages}; a fatal parse error leaves a file unanalysed
    if not isinstance(d, list) or not all(isinstance(x, dict) and isinstance(x.get("messages"), list) for x in d):
        sys.exit("sjson: eslint-security output is not a list of results with messages")
    if any(isinstance(m, dict) and m.get("fatal") for x in d for m in x["messages"]):
        sys.exit("sjson: eslint-security hit a fatal parse error")
    if any(isinstance(m, dict) and m.get("ruleId") is None and str(m.get("message", "")).startswith("File ignored") for x in d for m in x["messages"]):
        sys.exit("sjson: eslint-security skipped an ignored file")  # an ignored file was not analysed: not a clean run
elif kind == "kics":  # queries is a list, or null when clean
    if not isinstance(d, dict) or "queries" not in d or not (d["queries"] is None or isinstance(d["queries"], list)):
        sys.exit("sjson: kics output has no queries list")
elif kind == "govulncheck":  # every run starts with a config message: without one the output is not govulncheck's
    if not any(isinstance(x, dict) and isinstance(x.get("config"), dict) for x in d):
        sys.exit("sjson: govulncheck output has no config message")
elif kind == "checkov":
    ds = d if isinstance(d, list) else [d]
    # Nothing applicable to check (empty or variables-only .tf): checkov prints a flat summary with no "results", which is a clean file, not unparseable output.
    ds = [{"results": {}} if isinstance(x, dict) and "results" not in x and x.get("parsing_errors") == 0 and x.get("failed") == 0 else x for x in ds]
    if not ds or not all(isinstance(x, dict) and isinstance(x.get("results"), dict) for x in ds):
        sys.exit("sjson: checkov output has no results object")
elif kind in ("trufflehog", "codeql", "flawfinder", "devskim", "tfsec", "ansible-lint", "pmd", "solhint", "slither", "skillspector"):  # SARIF: runs[].results[]; a clean scan still prints the document with "results": []
    if not isinstance(d, dict) or not isinstance(d.get("runs"), list) or not d["runs"] or not all(isinstance(x, dict) and isinstance(x.get("results"), list) for x in d["runs"]):
        sys.exit(f"sjson: {kind} output has no SARIF runs[].results list")
elif kind == "guarddog":  # results: rule -> hits; errors: rule -> why it did not run (its key stays in results, empty). A rule error costs that rule only: the other hits stay and a not-checked row names it
    if not isinstance(d, dict) or not isinstance(d.get("results"), dict) or not isinstance(d.get("errors") or {}, dict) or not any(str(r).startswith("threat-") for r in (*d["results"], *(d.get("errors") or {}))):
        sys.exit("sjson: guarddog output has no results object or no threat-* rule")
elif not isinstance(d, dict) or not isinstance(d.get("results"), list):
    sys.exit(f"sjson: {kind} output has no results list")
rows = []
if kind == "gitleaks":  # Secret is read only to hash it for the allowlist and to classify linkedin rows (lf); Match is never read, and neither is ever printed
    # Rewrite-proof allowlist: "rule path-glob sha256(secret)" lines (not the commit fingerprint, which a history rewrite breaks).
    # Fail closed: any unreadable or malformed line voids the whole list and every finding is kept.
    al = []
    try:
        for l in open(os.environ.get("GL_ALLOW") or os.devnull, encoding="utf-8"):
            if l.strip() and not l.lstrip().startswith("#"):
                a = l.split()
                if len(a) != 3 or not re.fullmatch(r"[0-9a-fA-F]{64}", a[2]) or a[2].lower() == hashlib.sha256(b"").hexdigest():
                    raise ValueError(l.strip()[:40])
                al.append((a[0], a[1], a[2].lower()))
    except (ValueError, OSError) as e:  # UnicodeDecodeError is a ValueError
        print(f"review_checks: .gitleaks-allow ignored, malformed ({type(e).__name__}); all findings kept", file=sys.stderr)
        al = []
    def rx(g):  # segment-aware: * and ? stop at /, ** crosses it
        return re.compile(re.sub(r"\*\*|\*|\?|[^*?]+", lambda m: {"**": ".*", "*": "[^/]*", "?": "[^/]"}.get(m[0]) or re.escape(m[0]), g) + r"\Z")
    def allowed(r):
        sec = r.get("Secret") or ""
        if not sec:
            return False
        h = hashlib.sha256(sec.encode()).hexdigest()
        f = (r.get("File") or "").removeprefix("./")
        return any(a[0] == r.get("RuleID") and a[2] == h and rx(a[1]).match(f) for a in al)
    ign = set()  # .gitleaksignore: one fingerprint per line, "#" comments; unreadable -> keep every finding
    try:
        ign = {l.strip().removeprefix("./") for l in open(os.environ.get("GL_IGNORE") or os.devnull, encoding="utf-8") if l.strip() and not l.lstrip().startswith("#")}
    except (ValueError, OSError):
        print("review_checks: .gitleaksignore unreadable; all findings kept", file=sys.stderr)
    kept = [r for r in d if not allowed(r) and (r.get("Fingerprint") or "").removeprefix("./") not in ign]
    if len(kept) < len(d):
        print(f"review_checks: .gitleaks-allow/.gitleaksignore suppressed {len(d) - len(kept)} finding(s)", file=sys.stderr)
    rows = [(r.get("File"), r.get("StartLine"), r.get("RuleID"), (r.get("Description") or "secret detected") + (f" [likely-fixture: {w}]" if (w := lf(r.get("RuleID"), r.get("File") or "", r.get("StartLine") or 0, r.get("Secret") or "")) else ""),
             hashlib.sha256(r["Secret"].encode()).hexdigest() if r.get("Secret") else "") for r in kept]  # last: a hidden column, the secret's hash
elif kind.startswith("trivy"):
    for r in d.get("Results") or []:  # Secrets only in the secret-only fallback, and never the Match (it would leak the value)
        if kind == "trivy-secret": rows += [(r["Target"], s.get("StartLine", 0), s.get("RuleID"), s.get("Title", "secret detected")) for s in r.get("Secrets") or []]
        lo = lambda x: not show_hyg and str(x.get("Severity")).upper() == "LOW"
        hidden += sum(map(lo, (r.get("Vulnerabilities") or []) + (r.get("Misconfigurations") or [])))
        rows += [(r["Target"], 0, v.get("VulnerabilityID"), f"{dsev(v.get('Severity'))}: {v.get('PkgName')}@{v.get('InstalledVersion')}: {v.get('Title', '')}", ",".join(filter(None, [v.get("VulnerabilityID"), *(v.get("VendorIDs") or [])]))) for v in r.get("Vulnerabilities") or [] if not lo(v)]
        for m in r.get("Misconfigurations") or []:
            if lo(m): continue
            if not show_hyg and (m.get("ID") in HYG or m.get("AVDID") in HYG): hidden += 1; continue
            cm = m.get("CauseMetadata") or {}
            msg = m.get("Message") or ""
            # names after a capitalised kind ("Container 'app' of Deployment 'web'") and the resource itself are not the offending key; the last dotted segment of the rest is
            skip = set(re.findall(r"[A-Z]\w* '([^']+)'", msg)) | set(re.split(r"[/\s]+", cm.get("Resource") or ""))
            words = [t.split(".")[-1] for t in re.findall(r"'([^']+)'", msg)]
            rows.append((r["Target"], keyline(r["Target"], cm.get("StartLine", 0), cm.get("EndLine", 0), words, skip, r["Target"].lower().endswith((".yaml", ".yml"))), m.get("ID"), f"{dsev(m.get('Severity'))}: {m.get('Title', '')}"))
elif kind == "audit":
    # "-" placeholders: the caller's `read` collapses empty leading TSV fields; it supplies the lockfile path itself
    rows += [("-", 0, k, f"{dsev(v.get('severity'))}: {v.get('name', k)}") for k, v in (d.get("vulnerabilities") or {}).items()]
    rows += [("-", 0, a.get("github_advisory_id") or k, f"{dsev(a.get('severity'))}: {a.get('module_name')}: {a.get('title', '')}") for k, a in (d.get("advisories") or {}).items()]
    rows += [("-", 0, v.get("id"), f"unrated: {p.get('name')}@{p.get('version')}") for p in d.get("dependencies") or [] for v in p.get("vulns") or []]
elif kind == "zizmor":  # row is 0-based in json-v1; fixes and snippets are never read
    for x in d:  # run with the auditor persona: keep what the default persona shows, plus self-hosted-runner
        if (x.get("determinations") or {}).get("persona", "Regular") != "Regular" and x.get("ident") != "self-hosted-runner": continue
        ls = x.get("locations") or [{}]  # the Primary location is the offending line; ls[0] can be a Related span (the enclosing job, a line above)
        l = next((c for c in ls if (c.get("symbolic") or {}).get("kind") == "Primary"), ls[0])
        f = (((l.get("symbolic") or {}).get("key") or {}).get("Local") or {}).get("verbatim_path")
        r = (((l.get("concrete") or {}).get("location") or {}).get("start_point") or {}).get("row", -1)
        rows.append((nf(f), r + 1, x.get("ident"), x.get("desc", "")))
elif kind == "bandit":  # issue_text (B105 embeds the secret) and code are never read
    rows = [(os.path.relpath(r["filename"]), r.get("line_number", 0), r.get("test_id"), r.get("test_name", "see the bandit docs for this test id") + cw(r.get("issue_cwe"), r.get("issue_severity"))) for r in d["results"]]
    if d.get("errors"):  # bandit exits 0 and lists a file it could not parse only here
        part([e.get("filename") if isinstance(e, dict) else None for e in d["errors"]], bool(rows), "Fix the syntax error or review them by hand.")
elif kind == "ruff-security":  # the S rules (flake8-bandit); messages name the construct, never the value
    rows = [(os.path.relpath(r["filename"]), (r.get("location") or {}).get("row", 0), r.get("code"), cl(r.get("message", ""))) for r in d]
elif kind == "eslint-security":  # only security rules: the project's config may carry style rules too; ruleId null = an ignore or config note
    SEC = re.compile(r"(security|no-unsanitized)/|regexp/no-super-linear-(backtracking|move)$|(no-eval|no-implied-eval|no-new-func|no-script-url)$")
    rows = [(os.path.relpath(x["filePath"]), m.get("line") or 0, m["ruleId"], cl(m.get("message", ""))) for x in d for m in x["messages"] if isinstance(m, dict) and isinstance(m.get("ruleId"), str) and SEC.match(m["ruleId"])]
elif kind == "kics":  # actual_value and expected_value are never read (a secrets query can quote the value); of a Dockerfile place the instruction is kept, its text is not, see apart()
    rows, seen = [], {}
    for q, f in ((q, f) for q in d["queries"] or [] for f in q.get("files") or []):
        key = str(f.get("search_key")); short = re.sub(r"(?is)^(FROM=\{\{.*?\}\}\.(?:\{\{)?[a-z]*).*", r"\1", key)
        r = (os.path.relpath(f.get("file_name") or "-"), f.get("line") or 0, q.get("query_name"), f"{q.get('severity')}: {short}")
        rows.append((*r[:3], cl(r[3]) + apart(seen, r, key)))
elif kind == "kube-linter":  # a report with no file path cannot be attributed to a changed file: "-" is dropped and counted by the caller
    rows = [(os.path.relpath(((r.get("Object") or {}).get("Metadata") or {}).get("FilePath") or "-"), 0, r.get("Check"), cl((r.get("Diagnostic") or {}).get("Message", ""))) for r in d["Reports"] or []]
elif kind == "kube-score":  # grade 1 critical, 5 warning (7 almost OK and 10 OK are not findings); skipped checks never count; a check with no comment still gets one row
    rows = [(os.path.relpath(o.get("file_name") or "-"), o.get("file_row") or 0, (t.get("check") or {}).get("id"), cl(f"{'CRITICAL' if t['grade'] <= 1 else 'WARNING'}: {(t.get('check') or {}).get('name')}: {c.get('summary', '')}")) for o in d for t in (o["checks"] or []) if isinstance(t, dict) and isinstance(t.get("grade"), int) and t["grade"] <= 5 and not t.get("skipped") for c in (t.get("comments") or [{}])]
elif kind == "kubescape":  # failed controls only (passed, skipped and irrelevant are not findings); the path comes from the resource the result names ("-" when it names none); the caller (one target per run) maps it back to the scanned file or fails closed
    src = {r.get("resourceID"): r.get("source") or {} for r in d["resources"] if isinstance(r, dict)}
    st = lambda c: c["status"].get("status") if isinstance(c.get("status"), dict) else c.get("status")
    rows = [(cl(os.path.relpath(src.get(o.get("resourceID"), {}).get("relativePath") or "-")), 0, cl(c.get("controlID")), cl(f"failed: {c.get('name')}")) for o in d["results"] if isinstance(o, dict) for c in o.get("controls") or [] if isinstance(c, dict) and st(c) == "failed"]
elif kind == "retire":  # one row per vulnerability of a detected library: rule = first CVE (a list, or a bare string), else retire-js; line 0. A row path that is absolute, "-" or outside the repo cannot be attributed to a changed file: the run fails closed, never drops it
    idn = lambda v: v["identifiers"] if isinstance(v.get("identifiers"), dict) else {}
    rows = []
    for x in d["data"]:
        for r in x.get("results") or []:
            for v in r.get("vulnerabilities") or []:
                if not isinstance(r, dict) or not isinstance(v, dict): sys.exit("sjson: retire result is not an object")
                f = x.get("file")
                if not isinstance(f, str) or f in ("", "-") or os.path.isabs(f) or os.path.normpath(f).startswith(".."): sys.exit(f"sjson: retire row path {cl(f)!r} is absolute, missing or outside the repo")
                c = idn(v).get("CVE"); c = [c] if isinstance(c, str) else c
                rows.append((cl(os.path.normpath(f)), 0, cl((c or ["retire-js"])[0]), cl(f"{v.get('severity') or 'unknown'}: {r.get('component')} {r.get('version')}: {idn(v).get('summary', '')}")))
elif kind == "staticcheck":  # severity is omitted when empty; the check code (SA1000, S1000, ST1000, U1000) is the rule
    rows = [(os.path.relpath(x["location"].get("file") or "-"), x["location"].get("line") or 0, x["code"], cl(f"{x.get('severity') or 'warning'}: {x['message']}")) for x in d]
elif kind == "cargo-deny":  # only error-level diagnostics (deny.toml sets what is an error); rows land on Cargo.lock: the dependency is the fix site
    rows = [("Cargo.lock", 0, cl((x.get("fields") or {}).get("code") or "cargo-deny"), cl(f"error: {(x.get('fields') or {}).get('message')}")) for x in d if x.get("type") == "diagnostic" and (x.get("fields") or {}).get("severity") in ("error", "bug")]
elif kind == "cargo-audit":  # advisory id, then package@version and the advisory title
    rows = [("Cargo.lock", 0, cl(x["advisory"]["id"]), cl(f"unrated: {x['package'].get('name')}@{x['package'].get('version')}: {x['advisory'].get('title', '')}")) for x in d["vulnerabilities"]["list"]]  # rustsec advisories carry a CVSS vector at most, no severity field: always unrated
elif kind == "tflint":  # message plus rule severity; callers and the rule link are not read
    rows = [(os.path.relpath((i.get("range") or {}).get("filename") or "-"), ((i.get("range") or {}).get("start") or {}).get("line") or 0, (i.get("rule") or {}).get("name"), cl(f"{(i.get('rule') or {}).get('severity')}: {i.get('message', '')}")) for i in d["issues"]]
elif kind == "bundler-audit":  # file is the caller's lockfile ("-" placeholder as for grype); advisory id, gem@version, title and criticality; the advisory description is never read
    for x in d["results"]:
        if x["type"] == "insecure_source": rows.append(("-", 0, "insecure-source", f"insecure gem source: {x['source']}"))
        else: rows.append(("-", 0, x["advisory"]["id"], f"{dsev(x['advisory'].get('criticality'))}: {x['gem'].get('name')}@{x['gem'].get('version')}: {x['advisory'].get('title', '')} (criticality: {x['advisory'].get('criticality')})"))
elif kind == "cfn-lint":  # Error and Warning levels are findings, Informational is not; the template's own message text is the only free text read
    rows = [(os.path.relpath(x["Filename"]), x["Location"]["Start"]["LineNumber"], x["Rule"]["Id"], cl(f"{x['Level']}: {x.get('Message', '')}")) for x in d if x["Level"] in ("Error", "Warning")]
elif kind == "rubocop":  # Security department offenses only (--only Security): cop name is the rule, severity and message are the text read
    rows = [(os.path.relpath(x["path"]), o["location"]["start_line"], o["cop_name"], cl(f"{o['severity']}: {o.get('message', '')}")) for x in d["files"] for o in x["offenses"] if o["cop_name"].startswith("Security/")]
elif kind == "brakeman":  # confirm/high/medium/weak is brakeman's own confidence, carried in the message
    rows = [(nf(r.get("file")), r.get("line") or 0, r.get("check_name"), cl(f"{r.get('warning_type')}: {r.get('message')} (confidence: {r.get('confidence')})")) for r in d["warnings"]]
elif kind == "mobsfscan":  # severity is per rule: ERROR and WARNING are findings, INFO is not
    for rid, r in d["results"].items():
        md = r.get("metadata") or {}
        for f in (r.get("files") or []) if md.get("severity") in ("ERROR", "WARNING") else []:
            ln = (f.get("match_lines") or [0])[0]
            rows.append((os.path.relpath(f.get("file_path") or "-"), ln if isinstance(ln, int) else 0, cl(rid), cl(f"{md['severity']}: {md.get('description', '')}")))
elif kind == "njsscan":  # same per-rule severity as mobsfscan, over both the nodejs and templates sections
    for sec in ("nodejs", "templates"):
        for rid, r in d[sec].items():
            md = r.get("metadata") or {}
            for f in (r.get("files") or []) if md.get("severity") in ("ERROR", "WARNING") else []:
                ln = (f.get("match_lines") or [0])[0]
                rows.append((os.path.relpath(f.get("file_path") or "-"), ln if isinstance(ln, int) else 0, cl(rid), cl(f"{md['severity']}: {md.get('description', '')}") + ("" if os.environ.get("REVIEW_ROW_KEY") == "1" else cw(md.get("cwe")))))  # the repeat audit keeps the old text, or a known row would be new
elif kind == "sobelow":  # rows for every finding, the confidence tier in the message; the scan covers the whole app, the shell keeps changed files
    rows = [(os.path.relpath(x["file"]), x["line"] if isinstance(x.get("line"), int) else 0, cl(x["type"]), cl(f"{t} confidence")) for t in ("high", "medium", "low") for x in d["findings"][t + "_confidence"]]
elif kind == "detect-secrets":  # one row per potential secret; the message never carries the hashed or plain value
    rows = []
    for fn, v in d["results"].items():
        for x in v:
            n = x["line_number"] if isinstance(x.get("line_number"), int) else 0
            w = lf(x["type"], os.path.relpath(fn), n) if x["type"] == "Basic Auth Credentials" else ""  # strict URI placeholder rule, as trufflehog
            rows.append((os.path.relpath(fn), n, cl(x["type"]), "potential secret (value not printed)" + (f" [likely-fixture: {w}]" if w else "")))
elif kind == "psalm":  # taint findings only (is_security); psalm exits 2 on any issue
    rows = [(nf(x["file_name"]), x["line_from"], cl(x.get("type")), cl(f"{x.get('severity')}: {x.get('message')}")) for x in d if x.get("is_security")]
elif kind == "gosec":
    for r in d["Issues"] or []:
        if not show_hyg and r.get("rule_id") in HYGO: hidden += 1; continue
        ln = str(r.get("line", "0")).split("-")[0]
        rows.append((os.path.relpath(r["file"]), int(ln) if ln.isdigit() else 0, r.get("rule_id"), r.get("details", "") + cw(r.get("cwe"), "MEDIUM" if (r.get("severity"), r.get("confidence")) == ("HIGH", "LOW") and os.environ.get("REVIEW_ROW_KEY") != "1" else r.get("severity"))))  # a guess by gosec's own word is not high; the repeat audit keeps the old text, or a known row would be new
elif kind == "govulncheck":  # only called vulnerabilities: the first trace frame is the vulnerable symbol, the last the entry point in this repo; a frame with no function is imported-only, not reachable
    seen = set()
    for x in d:
        f = x.get("finding") if isinstance(x, dict) else None
        tr = [fr for fr in ((f or {}).get("trace") or []) if isinstance(fr, dict)]
        if not tr or not tr[0].get("function"): continue
        top, pos = tr[0], next((fr["position"] for fr in reversed(tr) if isinstance(fr.get("position"), dict)), {})
        k = (f.get("osv"), top.get("package"), top.get("function"))
        if k in seen: continue
        seen.add(k)
        site = f"{os.path.relpath(pos['filename'])}:{pos.get('line', 0)}" if pos.get("filename") else "an unknown call site"
        fix = f"; fixed in {f['fixed_version']}" if f.get("fixed_version") else ""
        rows.append(("go.mod", 0, cl(f.get("osv")), cl(f"{top.get('module')}@{top.get('version')} {top.get('package')}.{top.get('function')} is called from {site}{fix}")))  # the dependency is the fix site: rows land on go.mod
elif kind == "grype":  # file comes from the caller (it scanned one target); "-" placeholder: the caller's `read` collapses an empty leading field
    for m in d["matches"]:
        v, a = m.get("vulnerability") or {}, m.get("artifact") or {}
        rows.append(("-", 0, v.get("id"), f"{dsev(v.get('severity'))}: {a.get('name')}@{a.get('version')}: {redact(v.get('description') or '')[:200]}"))
elif kind == "checkov":  # code_block is never read; file_path starts at another folder for Terraform, so the row takes the absolute path
    al, seen = f"/{os.path.basename(os.environ['SL_CWD'])}/alone/", set()  # <temp folder>/alone/<n>/<file>: the file's copy, so its rows are the file's, and one that both show counts once
    own = lambda p: p.split(al, 1)[1].split("/", 1)[1] if al in p else p
    for x in ds:
        for c in sorted(x["results"].get("failed_checks") or [], key=lambda c: al in (c.get("file_abs_path") or "")):
            fr = (c.get("file_line_range") or [0, 0]) + [0]
            k = own(c.get("file_abs_path") or ""); k = (os.path.relpath(k) if k else "-", c.get("check_id"), *fr)
            if k in seen: continue
            seen.add(k)
            if not show_hyg and c.get("check_id") in HYG: hidden += 1; continue
            ek = [([s for s in re.split(r"[./]", re.sub(r"\[\d+\]", "", str(k))) if s] or [""])[-1] for k in (c.get("check_result") or {}).get("evaluated_keys") or []]  # last non-index segment; checkov writes "access_logs/[0]/enabled"
            rows.append((k[0], keyline(k[0], fr[0], fr[1], ek), c.get("check_id"), c.get("check_name", "")))
    bad = [own(f) for x in ds for f in x["results"].get("parsing_errors") or []]
    if bad: part(bad, bool(rows), "Fix the syntax error or review them by hand.")
elif kind == "hadolint":
    hl = lambda r: not show_hyg and r.get("level") in ("info", "style")
    hidden += sum(map(hl, d))
    rows = [(r.get("file"), r.get("line", 0), r.get("code"), r.get("message", "")) for r in d if not hl(r)]
elif kind == "scorecard":  # one row per check below 10 (9 = one binary, still a hit); -1 = inconclusive, ignored; file "."
    rows = [(".", 0, "scorecard-" + c["name"], f"score {c['score']}/10: {c.get('reason', '')}") for c in d["checks"] if 0 <= c["score"] < 10]
elif kind == "actionlint":  # snippet is never read; the rule is actionlint's error kind
    rows = [(nf(r.get("filepath")), r.get("line", 0), r.get("kind"), r.get("message", "")) for r in d]
elif kind == "semgrep":
    # semgrep prefixes every rule id with the dotted directory of the config file that defines it, which leaks the local path into reports: strip it.
    # pfx mirrors semgrep's own convert_config_id_to_prefix; ids with no such prefix (registry rules) never match, so nothing is cut.
    def pfx(f):
        p = pathlib.Path(f)
        try: p = p.relative_to(pathlib.Path.cwd())
        except ValueError: pass
        s = ".".join(p.parts[:-1]).lstrip("./").lstrip(".")
        return re.sub(r"[^a-zA-Z0-9._-]", "", s + "." if s else "")
    fs = []
    for c in filter(None, os.environ.get("SG_CFG", "").split("\n")):
        fs += [os.path.join(a, "x") for a, _, _ in os.walk(c)] if os.path.isdir(c) else [c]
    ps = sorted({pfx(f) for f in fs} - {""}, key=len, reverse=True)
    cid = lambda i: next((i[len(q):] for q in ps if isinstance(i, str) and i.startswith(q)), i)
    rows = [(r["path"], r["start"]["line"], cid(r.get("check_id")), (r.get("extra") or {}).get("message", "") + cw(((r.get("extra") or {}).get("metadata") or {}).get("cwe"), (r.get("extra") or {}).get("severity"))) for r in d["results"]]
    # Registry-pack rule left out as noise: 8 of 8 of its rows in a 25-row sample of pack rows were log lines with nothing to act on.
    noisy = "javascript.lang.security.audit.unsafe-formatstring.unsafe-formatstring"
    if os.environ.get("REVIEW_SEMGREP_CONFIG") and any(r[2] == noisy for r in rows): print(f"review_checks: the noise filter leaves out {noisy}, which REVIEW_SEMGREP_CONFIG selects", file=sys.stderr)
    rows = [r for r in rows if r[2] != noisy]
    def ex4(f):
        """True when the nearest package.json at or above f (inside the repo) that names express pins major 4 and no manifest on the way lists
        express-async-errors, express-promise-router or @awaitjs/express. Express 5 and those three forward a rejected async handler to the error
        middleware; an unknown spec (latest, *, workspace) or no manifest: False."""
        q, top = os.path.dirname(os.path.realpath(f)), os.path.realpath(os.getcwd())  # realpath: /tmp and /private/tmp are one dir
        while q == top or q.startswith(top + os.sep):
            try: j = json.load(open(os.path.join(q, "package.json"), encoding="utf-8"))
            except (OSError, ValueError): j = {}
            dep = {}
            for k in ("devDependencies", "dependencies"):
                v = j.get(k) if isinstance(j, dict) else None
                dep.update(v if isinstance(v, dict) else {})
            if {"express-async-errors", "express-promise-router", "@awaitjs/express"} & dep.keys(): return False
            if "express" in dep: return bool(re.match(r"\D*4(\D|$)", str(dep["express"])))
            if q == top: break
            q = os.path.dirname(q)
        return False
    rows = [x for x in rows if x[2] != "perun.js.express4-async-throw" or ex4(x[0])]  # semgrep cannot read package.json: the rule's rows stand only under Express 4
elif kind in ("codeql", "flawfinder", "devskim", "tfsec", "ansible-lint", "pmd", "solhint", "slither", "skillspector"):  # SARIF: ruleId, uri, startLine and the query's message text (never source); results with no location raise: unparseable, never dropped
    for run in d["runs"]:
        cwes = {}  # CodeQL only: rule id -> the CWE numbers its own tags name (the rules sit in the driver or in a query pack listed under extensions)
        if kind == "codeql" and os.environ.get("REVIEW_ROW_KEY") != "1":
            tl = run.get("tool") or {}
            for c in (tl.get("driver") or {}, *(tl.get("extensions") or [])):
                for q in c.get("rules") or []: cwes[q["id"]] = "".join(f" [CWE-{int(n)}]" for t in (q.get("properties") or {}).get("tags") or [] for n in re.findall(r"^external/cwe/cwe-(\d+)$", t))
        for r in run["results"]:
            p = r["locations"][0]["physicalLocation"]
            u = p["artifactLocation"]["uri"]
            if kind == "slither": u = os.path.relpath(os.path.join(os.path.realpath(os.environ["SL_CWD"]), u))  # slither ran from the temp dir (never the repo): its uri is relative to that dir, so map it to a repo path
            i, m = cl(r["ruleId"]), cl((r.get("message") or {}).get("text", ""))
            # A gap, not a finding: the tool stops at such a playbook, and its text holds paths of this computer. The org audit also deletes the settings that mock such a role.
            if kind == "ansible-lint" and (i in ("internal-error", "syntax-check[unknown-module]") or i == "syntax-check[specific]" and re.match("The role .* was not found in:", m)):
                i, m = "not-checked", "ansible-lint could not load this playbook here (often a role, module or file is missing on this computer): nothing else in it was checked"
            rows.append((nf(u), p.get("region", {}).get("startLine", 0), i, m[:200] + cwes.get(r["ruleId"], "")))
elif kind == "trufflehog":  # only ruleId (the detector), uri and startLine are read; the message is ours. A result with no location raises: unparseable, never dropped
    for run in d["runs"]:
        for r in run["results"]:
            p = r["locations"][0]["physicalLocation"]
            f, n = nf(p["artifactLocation"]["uri"]), p.get("region", {}).get("startLine", 0)
            if f.endswith(".gz"):  # X.gz beside X with the same bytes: scanned there. Any read or decode error keeps the row
                try:
                    import gzip
                    if os.path.exists(f[:-3]) and gzip.decompress(open(f, "rb").read()) == open(f[:-3], "rb").read(): continue
                except Exception: pass
            if re.search(r"(^|/)\.?(sprockets-)?manifest-[0-9a-f]{16,}\.json$", f): continue  # digest manifest: hex asset digests, not credentials
            # blob noise, dropped only in notebook/css-family blob types: trufflehog decodes base64, so a long base64 line in yaml/env/json/source/map can be a real encoded secret and is kept. A line number below 1 keeps its row (it would read the last line). .ipynb: a blob only as an output mime key at line start ("image/<type>":) or a data:<mime>;base64, URI, so a code-cell base64 or hex literal is kept. Other blob types: >=200 unbroken base64 chars, a wrapped base64 chunk, or >2000 chars. An unreadable line keeps its row
            if n >= 1 and f.endswith((".ipynb", ".css", ".scss", ".less", ".nb")):
                try:
                    ln = open(f, errors="replace").read().split("\n")[n - 1]
                    if f.endswith(".ipynb"): blob = re.match(r'\s*"image/[\w.+-]+"\s*:', ln) or re.search(r"data:[\w.+-]+/[\w.+-]+;base64,", ln)
                    else: blob = re.fullmatch(r"[A-Za-z0-9+/]{60,}={0,2}", re.sub(r"\\n|[\s\"',]", "", ln)) or re.search(r"[A-Za-z0-9+/=_-]{200}", ln) or len(ln) > 2000
                    if blob: continue
                except (OSError, IndexError): pass
            why = lf(r["ruleId"], f, n)
            rows.append((f, n, r["ruleId"], "secret detected (unverified: offline scan, --no-verification)" + (f" [likely-fixture: {why}]" if why else "")))
elif kind == "guarddog":  # threat-* rules only (capability-* fire on benign code); one row per rule from its first hit, relative to the package dir; code and match are source snippets and are never read
    for r, h in d["results"].items():
        if r.startswith("threat-") and h:
            f, _, l = str(h[0].get("location", "")).rpartition(":")
            rows.append((cl(f or "."), int(l) if l.isdigit() else 0, cl(r), f"{len(h)} hit(s): {cl(h[0].get('message', ''))[:200]} [heuristic]"))
    for r, e in sorted((d.get("errors") or {}).items()):
        rows.append((".", 0, "not-checked", f"rule {cl(r)} did not run ({cl(e)[:120]}); its hits were not checked"))
else:
    for r in d["results"]:
        for p in r.get("packages") or []:
            pk = p.get("package") or {}
            ms = {i: g.get("max_severity") for g in p.get("groups") or [] for i in g.get("ids") or []}  # CVSS score of the group the advisory sits in
            rows += [(r["source"]["path"], 0, v.get("id"), f"{dsev((v.get('database_specific') or {}).get('severity'), ms.get(v.get('id')))}: {pk.get('name')}@{pk.get('version')}: {v.get('summary', '')}", ",".join(filter(None, [v.get("id"), *(v.get("aliases") or [])])))
                     for v in p.get("vulnerabilities") or []]
err = kind in ("semgrep", "guarddog") and d.get("errors")
rc = 3 if err else 0  # 3 = the scan was partial (rows may be empty); 4 = errors on every scanned file and no findings. Decided on the findings alone: the not-checked rows below are added after
if err and not rows:  # errors and no findings: partial when some scanned file raised no error, else exit 4 (nothing usable was scanned)
    bad = {e.get("path") if isinstance(e, dict) else None for e in err}
    rc = 3 if None not in bad and len(set((d.get("paths") or {}).get("scanned") or [])) > len(bad) else 4
if kind == "semgrep" and not rows and not err and (d.get("paths") or {}).get("scanned") == []: rc = 5  # semgrep scanned none of the files (all filtered or excluded): not a clean pass
if kind == "semgrep" and rc == 3:  # name what semgrep could not fully read, at any level (a warn-level parse error is never downgraded to clean): counts by type and level on stderr, one not-checked row per errored path
    by, files = collections.Counter(), {}  # "<type> (<level>)" -> errors; path -> its distinct "<type>, <level>" pairs. An error with no path is counted, not rowed
    for e in err if isinstance(err, list) else [err]:
        e = e if isinstance(e, dict) else {}
        ty = e.get("type"); ty = ty[0] if isinstance(ty, list) and ty else ty  # a PartialParsing error is ["PartialParsing", [locations]]
        ty, lv = (str(x) if x else "unknown" for x in (ty, e.get("level")))
        by[f"{ty} ({lv})"] += 1
        if isinstance(e.get("path"), str) and e["path"]: files.setdefault(e["path"], {})[f"{ty}, {lv}"] = 1
    # ponytail: 20 named files per chunk (the stderr counts stay exact), then one row for the rest; raise the cap if a reviewer needs every path
    gp = sorted(files)
    rows += [(cl(p), 0, "not-checked", f"semgrep could not fully read this file ({'; '.join(files[p])}); rules may have missed part of it") for p in gp[:20]]
    if len(gp) > 20:  # path ".": an empty leading field would collapse in the caller's TSV read. The first unlisted path keeps each chunk's row unique (chunks hold disjoint files), else the closing dedup of identical not-checked rows would merge two chunks with equal counts into one
        rows.append((".", 0, "not-checked", f"semgrep could not fully read {len(gp) - 20} more file(s) ({len(gp)} with errors in this chunk; the first 20 in path order are listed, the rest start at {cl(gp[20])}); rules may have missed part of them"))
    sc = d.get("paths"); sc = sc.get("scanned") if isinstance(sc, dict) else None
    sc = {str(x) for x in sc} if isinstance(sc, list) else set()
    print(f"review_checks: partial: semgrep ran but reported errors (coverage incomplete; findings above are real) ({sum(by.values())} error(s) on {len(sc & set(gp))} of {len(sc)} scanned file(s): "
          + ", ".join(f"{k} x{n}" for k, n in sorted(by.items(), key=lambda kn: (-kn[1], kn[0]))) + ("; see not-checked rows)" if gp else ")"), file=sys.stderr)
if gap: rows.append((".", 0, "not-checked", gap)); rc = 3  # "." and not "": an empty first field collapses in the shell's read
if hidden: open(os.environ["HYG_COUNT"], "a").write(f"{hidden}\n")
for row in rows:
    print("\t".join(str(x).replace("\t", " ").replace("\n", " ") for x in row))
sys.exit(rc)
PY
}

# The allowlist template's skip paths as one ERE, set only while the repo has no .gitleaks.toml of its own (gitleaks then uses the template); trufflehog applies the same list below.
tplre=; tplwhat="under .history/, fixtures/, testdata/, generated registry JSON or lockfiles"
[ -f .gitleaks.toml ] || tplre=$(sed -n "s/^  '''\(.*\)''',\$/\1/p" "$here/../templates/gitleaks.toml" 2>/dev/null | paste -sd'|' - || true)
if have gitleaks; then
  # Airtable object IDs (17 chars) match airtable-api-key's shape; one global [[allowlists]] block drops them, added to every gitleaks config below. Needs gitleaks >= 8.25.1 (8.25.0 had the global table broken): older builds get no block.
  glal=; gv=$(gitleaks version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)
  # A repo config without useDefault has no airtable-api-key rule, and targetRules naming a missing rule fails the whole load: no block then.
  if [ "$(printf '%s\n8.25.1\n' "$gv" | sort -V | head -1)" = 8.25.1 ] && { [ ! -f .gitleaks.toml ] || grep -qE '^[[:space:]]*useDefault[[:space:]]*=[[:space:]]*true' .gitleaks.toml; }; then glal=$td/airtable.toml; cat >"$glal" <<'EOT'
[[allowlists]]
description = "Airtable object IDs (rec/app/tbl/fld/viw + 14 alnum): not API keys"
targetRules = ["airtable-api-key"]
regexes = ['''^(?:rec|app|tbl|fld|viw)[A-Za-z0-9]{14}$''']
EOT
  fi
  # Content-hash allowlist (templates/gitleaks.toml): trusted only as of BASE, so a change cannot approve its own secret.
  # A missing file or unresolvable base means an empty list; an entry the change adds or edits is itself a finding.
  export GL_ALLOW=$gla; git show "$ref:.gitleaks-allow" >"$gla" 2>/dev/null || : >"$gla"
  if [ -f .gitleaks-allow ] && ! cmp -s .gitleaks-allow "$gla"; then add gitleaks .gitleaks-allow 0 allowlist-changed "allowlist differs from $ref; the change's entries are NOT applied, review them"; fi
  # .gitleaksignore (fingerprints) is likewise read as of BASE (HEAD under --full), never from the working tree.
  export GL_IGNORE=$gli; git show "$ref:.gitleaksignore" >"$gli" 2>/dev/null || : >"$gli"
  glcfg=(); [ -f .gitleaks.toml ] || glcfg=(--config "$here/../templates/gitleaks.toml") # no repo config: use the allowlist template
  if [ -n "$tplre" ]; then # say what the template hides, so a skipped file is never silent
    skipped=$(printf '%s\n' "$files" | grep -cE "$tplre" || true)
    [ "${skipped:-0}" -eq 0 ] || echo "review_checks: gitleaks template skipped $skipped changed file(s) $tplwhat" >&2
  fi
  # One BASE-derived config for the batch and per-file paths: BASE's .gitleaks.toml (else the template, else defaults), never the working tree's, so a change cannot allowlist its own secret.
  glx=$td/glx.toml; gb=$td/batch-base.toml; git show "$ref:.gitleaks.toml" >"$gb" 2>/dev/null || gb=
  if [ -n "$gb" ]; then printf '[extend]\npath = "%s"\n' "$gb" >"$glx"; elif [ -n "${glcfg[1]:-}" ]; then printf '[extend]\npath = "%s"\n' "${glcfg[1]}" >"$glx"; else printf '[extend]\nuseDefault = true\n' >"$glx"; fi
  if [ "$bt" = 1 ]; then # one batched scan of the working tree; only tracked, non-vendored files are reported
    : >"$rep"; glw=$td/glw # extend the config; skip vendored trees at scan time
    vk='[allowlist]'; [ -z "$glal" ] || vk='[[allowlists]]' # the global table cannot sit beside the deprecated [allowlist]
    cp "$glx" "$glw"
    printf '%s\npaths = [\x27\x27\x27(^|/)(node_modules|vendor|\\.claude/worktrees)/\x27\x27\x27]\n' "$vk" >>"$glw"
    [ -z "$glal" ] || cat "$glal" >>"$glw"
    gcd=$PWD; gsub=$td/gl-src # diff mode: scan a temp copy of only the changed files (a whole-tree scan is a perf cliff just past the threshold); --full keeps the whole tree
    if [ "$full" = 0 ]; then
      mkdir -p "$gsub"; while IFS= read -r f; do [ ! -f "$f" ] || printf '%s\n' "$f"; done <<<"$files" >"$td/gl-list"
      tar -cf - -T "$td/gl-list" 2>/dev/null | tar -xf - -C "$gsub"; cd "$gsub"
    fi
    gok=0; run_one gitleaks gitleaks detect --config "$glw" --gitleaks-ignore-path "$gli" --no-git --no-banner --exit-code 0 -f json -r "$rep" -s . || gok=1
    cd "$gcd"
    if [ "$gok" = 0 ] && scan_ok gitleaks; then
      [ -s "$rep" ] || echo '[]' >"$rep"
      if sjson gitleaks "$rep" >"$tsv"; then
        while IFS=$'\t' read -r f l r m h; do f=${f#./}; grep -qxF -- "$f" "$td/files" && add gitleaks "$f" "$l" "$r" "$m" "$h"; done <"$tsv"
      else skip gitleaks "unparseable report; secrets were not scanned"; fi
    fi
  else
    cp "$glx" "$td/glc.toml"; [ -z "$glal" ] || cat "$glal" >>"$td/glc.toml"; pcfg=(--config "$td/glc.toml")
    while IFS= read -r f; do
      [ -f "$f" ] || continue
      : >"$rep" # a stale report from the previous file must never be read for this one
      run_one gitleaks gitleaks detect ${pcfg[@]+"${pcfg[@]}"} --gitleaks-ignore-path "$gli" --no-git --no-banner --exit-code 0 -f json -r "$rep" -s "./$f" || continue
      scan_ok gitleaks || continue
      [ -s "$rep" ] || echo '[]' >"$rep" # gitleaks may leave an empty report for a clean file
      sjson gitleaks "$rep" >"$tsv" || { skip gitleaks "unparseable report for $f"; continue; }
      while IFS=$'\t' read -r _ l r m h; do add gitleaks "$f" "$l" "$r" "$m" "$h"; done <"$tsv"
    done <<<"$files"
  fi
  # history: the commits BASE..HEAD adds, not just the final file state (never BASE...HEAD: that also scans every BASE-only commit when HEAD is behind).
  # Every diff review takes this pass too: it reads each commit of the branch, not only the final files.
  if [ "$hist" = 1 ] || { [ "$full" = 0 ] && git rev-parse -q --verify HEAD >/dev/null; }; then
    : >"$rep"; hb=$td/hist-base.toml; git show "$ref:.gitleaks.toml" >"$hb" 2>/dev/null || hb= # read as of BASE like .gitleaksignore, so a change cannot allowlist its own commits
    if [ -n "$hb" ]; then printf '[extend]\npath = "%s"\n' "$hb" >"$td/hist.toml"; else printf '[extend]\nuseDefault = true\n' >"$td/hist.toml"; fi
    if [ -n "$glal" ] && { [ -z "$hb" ] || grep -qE '^[[:space:]]*useDefault[[:space:]]*=[[:space:]]*true' "$hb"; }; then cat "$glal" >>"$td/hist.toml"; fi
    hc=(--config "$td/hist.toml")
    lo=(--log-opts "$base..HEAD"); [ "$full" = 0 ] || lo=(); [ -z "$hmax" ] || lo=(--log-opts "--max-count=$hmax") # default: only the commits since BASE (default origin/main, never a possibly stale local main)
    # source = the git directory, so that the accepted-finding list is the one read from BASE
    if run_one gitleaks-history gitleaks detect ${hc[@]+"${hc[@]}"} --gitleaks-ignore-path "$gli" --no-banner --exit-code 0 -f json -r "$rep" ${lo[@]+"${lo[@]}"} -s "$(git rev-parse --absolute-git-dir)" && scan_ok gitleaks-history; then
      [ -s "$rep" ] || echo '[]' >"$rep"
      if sjson gitleaks "$rep" >"$tsv"; then while IFS=$'\t' read -r f l r m h; do [[ $f =~ $XRE ]] || add gitleaks-history "$f" "$l" "$r" "$m" "$h"; done <"$tsv"
        # exposure triage of the same raw report (never prints a secret value; offline): one rotate-first row per distinct secret
        if [ -s "$tsv" ]; then # public or unknown visibility makes a default-branch secret "assume compromised" (gh missing, failing or past its 10 s bound = unknown)
          vis=
          if [ "${REVIEW_OFFLINE:-}" = 1 ]; then echo "review_checks: offline (REVIEW_OFFLINE=1): repository visibility not looked up, treated as unknown" >&2
          else vis=$(tmo=10 tlim gh repo view --json visibility -q .visibility 2>/dev/null | tr '[:upper:]' '[:lower:]') || vis=; fi
          case $vis in public|private) ;; internal) vis=private ;; *) vis=unknown ;; esac
          # likely-fixture rows are not triaged: only the fourth column (the message) carries the tag, so a path containing the text is not skipped
          awk -F'\t' '$4 !~ /\[likely-fixture:/' "$tsv" >"$td/keep.tsv"; if python3 -I "$here/secret_exposure_triage.py" "$rep" . --tsv --keep "$td/keep.tsv" --visibility "$vis" >"$td/exposure.tsv" 2>"$td/exposure.err"; then
            while IFS=$'\t' read -r f l r m; do [[ $f =~ $XRE ]] || add secret-exposure "$f" "$l" "$r" "$m"; done <"$td/exposure.tsv"
          else add secret-exposure "" 0 not-checked "exposure triage failed: $(head -c 200 "$td/exposure.err" | tr '\n' ' ')"; fi
        fi
      else skip gitleaks-history "unparseable report"; fi
      # git can die part way (a blob the clone left out cannot be fetched) and gitleaks still exits 0: what it read so far is kept, the pass is not complete
      ! grep -q '\[git\] fatal:' "$out" || skip gitleaks-history "history not read to its end"
      # a CI checkout holds one commit by default: the pass over it is complete and says nothing about the history
      [ "$full" = 0 ] || [ "$(git rev-parse --is-shallow-repository)" != true ] || add gitleaks-history "" 0 not-checked "shallow clone: older commits are not here, so findings may be missing; git fetch --unshallow, then run again"
    fi
    # without --history the pass is part of gitleaks in the "ran X / wired Y" line, and counted on its own only when it failed
    case " $failed " in *" gitleaks-history "*) [ "$hist" = 1 ] || wiredx+=" gitleaks-history" ;; esac
  fi
# the second test: a commit of the branch can hold a secret that no file has any more, so a diff with no files still needs the row
elif [ -n "$files" ] || { [ "$full" = 0 ] && [ -n "$(git log --format= --name-only "$base..HEAD" 2>/dev/null | grep . | grep -vE "$XRE")" ]; }; then add gitleaks "" 0 not-checked "$(command -v gitleaks >/dev/null && echo "heavy lease full" || echo "not installed"); secrets were not scanned"; fi

# trufflehog: a second secret detector set, with gitleaks' lease and degraded-nice handling. Offline (--no-verification never calls a provider; --no-update skips the version check). --sarif, never --json or the default
# output: those print the secret (--json as Raw, RawV2, Redacted and SecretParts), while SARIF holds only the detector, path, line and a fingerprint hash, so no value reaches $out, a row or the record. --log-level=-1 keeps the log quiet.
# --fail-on-scan-errors: an unreadable file or path exits 1 (a not-run row), where it would otherwise exit 0 and read as clean. Files are named explicitly, 200 per call like semgrep: the changed files, every tracked file under --full.
# Noise: the gitleaks template's skip paths (tplre, only without a repo .gitleaks.toml) are filtered from the file list here, because trufflehog's own --exclude-paths is ignored for files named on the command line (checked on 3.99.7).
# .gitleaksignore and .gitleaks-allow do not apply to it; its inline `trufflehog:ignore` comment does (tool-hub.md).
# A failed chunk (timeout, crash, or one unreadable file: --fail-on-scan-errors fails the whole call and prints nothing) is retried file by file, so one bad file costs only itself: passing files keep their rows,
# each file that still fails is a not-checked row (partial scope), and when no file passes the tool is "not run" as before: the retry gives up after 3 failures while none has passed. A passing chunk is never retried.
if have trufflehog; then
  tf=() tn=0
  while IFS= read -r f; do
    [ -f "$f" ] || continue
    if [ -n "$tplre" ] && [[ $f =~ $tplre ]]; then tn=$((tn + 1)); else tf+=("./$f"); fi
  done <<<"$files"
  [ "$tn" -eq 0 ] || echo "review_checks: trufflehog template skipped $tn changed file(s) $tplwhat" >&2
  [ ${#tf[@]} -gt 0 ] || wired=${wired/ trufflehog/} # nothing left to scan: no work, so the closing line never reads it as a scanner that did not run
  # tfscan FILE...: one call; 0 when it ran. A failure reports nothing yet (skip stays quiet via $skq): its reason is left in $tfw for the caller.
  tfscan() {
    skq=1 tfw=
    run_one trufflehog trufflehog --log-level=-1 --no-verification --no-update --sarif --fail-on-scan-errors filesystem "$@" && scan_ok trufflehog && { skq=; return 0; }
    tfw=$skq; skq=; return 1
  }
  # tfrows: the last call's findings ($ans) as rows; 1 when its output does not parse
  tfrows() { local f l r m; sjson trufflehog "$ans" >"$tsv" && while IFS=$'\t' read -r f l r m; do add trufflehog "$f" "$l" "$r" "$m"; done <"$tsv"; }
  for ((i = 0; i < ${#tf[@]}; i += 200)); do
    tfc=("${tf[@]:i:200}")
    if tfscan "${tfc[@]}"; then tfrows || skip trufflehog "unparseable output; secrets were not scanned"; continue; fi
    [ ${#tfc[@]} -gt 1 ] || { skip trufflehog "$tfw"; continue; } # one file: a retry is the same call
    # ponytail: while no file has passed alone, 3 failed single-file retries end the chunk as not run, so a crashed or hung tool costs 3 extra runs per chunk, not up to 200 timeboxed ones;
    # the price is that 3 or more unreadable files ahead of the first good one also read as not run (loud, never clean). Raise the 3 if that bites.
    tfwhy=$tfw tfgood=0 tfbad=() tfbw=()
    for f in "${tfc[@]}"; do
      if tfscan "$f" && tfrows; then tfgood=1; else tfbad+=("${f#./}"); tfbw+=("${tfw:-unparseable output}"); fi
      [ "$tfgood" = 1 ] || [ ${#tfbad[@]} -lt 3 ] || break
    done
    if [ "$tfgood" = 0 ]; then skip trufflehog "$tfwhy"; continue; fi # no file passes alone: the tool failed, not a file
    for ((j = 0; j < ${#tfbad[@]}; j++)); do add trufflehog "${tfbad[j]}" 0 not-checked "trufflehog failed on this file alone (${tfbw[j]}); it was not scanned for secrets"; done
    [ ${#tfbad[@]} -eq 0 ] || { echo "review_checks: partial: trufflehog could not scan ${#tfbad[@]} of ${#tfc[@]} file(s) of a failed chunk (each is a not-checked row)" >&2; case " $ran " in *" trufflehog(errors) "*) ;; *) ran+=" trufflehog(errors)" ;; esac; }
  done
elif [ -n "$files" ]; then add trufflehog "" 0 not-checked "$(command -v trufflehog >/dev/null && echo "heavy lease full" || echo "not installed"); secrets were not scanned"; fi

# go.mod, not go.sum: osv-scanner 2.x reads Go deps from go.mod only (a go.sum errors, exit 127, and reads as not run)
lock_files=$(changed '(^|/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|go\.mod|Cargo\.lock|poetry\.lock|requirements[^/]*\.txt|composer\.lock|npm-shrinkwrap\.json|bun\.lock|uv\.lock|pdm\.lock|Pipfile\.lock|Gemfile\.lock|packages\.lock\.json|gradle\.lockfile|mix\.lock|pubspec\.lock)$')
[ -z "$lock_files" ] || wired+=" osv-scanner"
# osvdb: REVIEW_OSV_DB_DIR, else (unless REVIEW_OSV=1 picked the online API) the provisioned osv-scanner cache once it holds a DB (provision_tools.sh --cache osv also honours an exported OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY). A cache without a DB is never used: osv-scanner then prints empty results, not an error, which would read as clean. Only this block reads it, so the registry-audit fallback below stays opt-in.
osvdb=${REVIEW_OSV_DB_DIR:-} osvcold=
if [ -n "$osvdb" ]; then [ -n "$(find "$osvdb" -type f -name '*.zip' 2>/dev/null | head -n1)" ] || osvcold=1
elif [ "${REVIEW_OSV:-}" != 1 ]; then osvdb=$(bash "$here/provision_tools.sh" --cache osv 2>/dev/null) || osvdb=; fi
if [ -z "$lock_files" ]; then :
elif [ "${REVIEW_OSV:-}" != 1 ] && [ -z "$osvdb" ]; then miss osv-scanner "warm the offline DB: provision_tools.sh --print"; skip osv-scanner "REVIEW_OSV not set; osv-scanner queries the OSV API"
elif [ -n "$osvcold" ]; then
  miss osv-scanner "warm the DB: osv-scanner --offline-vulnerabilities --download-offline-databases"
  skip osv-scanner "NOT CHECKED: no pre-seeded DB in REVIEW_OSV_DB_DIR=$osvdb; warm it once: OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY=$osvdb osv-scanner --offline-vulnerabilities --download-offline-databases ."
elif have osv-scanner; then
  # osvdb: pre-seeded DB, offline run (no TLS to api.osv.dev); the cache-dir env is osv-scanner's documented one.
  osvx=(); [ -z "$osvdb" ] || { export OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY=$osvdb; osvx=(--offline-vulnerabilities)
    stale_db osv "$osvdb" osv-scanner "OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY=$osvdb osv-scanner --offline-vulnerabilities --download-offline-databases ."; }
  if [ "${REVIEW_OFFLINE:-}" = 1 ]; then # without --no-resolve it asks api.deps.dev what the packages of a requirements file pull in
    osvx+=(--no-resolve)
    ! grep -qE '(^|/)requirements[^/]*\.txt$' <<<"$lock_files" || add osv-scanner "" 0 not-checked "offline: what the packages in requirements files pull in, and packages there without one fixed version, were not looked up"
  fi
  while IFS= read -r f; do
    run_one osv-scanner osv-scanner ${osvx[@]+"${osvx[@]}"} --format json -L "./$f" || continue
    if [ "$rc" = 127 ] && grep -q 'no offline version' "$out"; then case "$gap" in *"osv-scanner ("*) ;; *) miss osv-scanner "no offline DB for the ecosystem of $f: run bash $here/provision_tools.sh --print $PWD" ;; esac; fi
    [ "$rc" != 128 ] || { skip osv-scanner "no package sources"; continue; } # exit 128: osv-scanner found nothing to scan in this file
    scan_ok osv-scanner 1 || continue # exit 1 = vulnerabilities found
    sjson osv "$ans" >"$tsv" || { skip osv-scanner "unparseable output for $f"; continue; }
    cov+="$f"$'\n'; while IFS=$'\t' read -r _ l r m i; do add osv-scanner "$f" "$l" "$r" "$m" "$i"; done <"$tsv"
  done <<<"$lock_files"
fi

sgc=${REVIEW_SEMGREP_CONFIG:-} sgrepo=
# The repository's own rules never replace the bundled ones: they run as a second call that can only add rows (ids prefixed "repo.").
[ -n "$sgc" ] || for c in .semgrep.yml .semgrep; do [ -e "$c" ] && { sgrepo=$c; break; }; done
# opengrep (semgrep fork, no telemetry) stands in when semgrep is absent: same rules, never the registry pack. Its flags are unverified (not in its README), so a crash is a not-run row, never clean.
sgbin=semgrep sgsub=() sgx=(--metrics=off --disable-version-check --disable-nosem); command -v semgrep >/dev/null || ! command -v opengrep >/dev/null || { sgbin=opengrep sgsub=(scan) sgx=(); echo "review_checks: semgrep absent; using opengrep (same rules, no registry pack)" >&2; }
sgcfg=(--config "$sgc") sgsnap= sgnopack=
if [ -z "$sgc" ]; then # no operator config: bundled taint rules, plus the p/default registry pack unless REVIEW_SEMGREP_REGISTRY=0 (never --config auto)
  sgc=$here/../templates/semgrep-taint; sgcfg=(--config "$sgc")
  # The provisioned snapshot (a local file) stands in for p/default when present, so it loads without the network. REVIEW_OFFLINE=1 and REVIEW_SEMGREP_REGISTRY=cached (org audits) use that
  # snapshot or nothing: they never ask the registry, and a missing snapshot is a not-checked row below.
  if [ "${REVIEW_SEMGREP_REGISTRY:-1}" != 0 ] && [ "$sgbin" != opengrep ]; then
    if sgsnap=$(bash "$here/provision_tools.sh" --cache semgrep 2>/dev/null); then sgcfg+=(--config "$sgsnap")
    elif [ "${REVIEW_SEMGREP_REGISTRY:-}" = cached ] || [ "${REVIEW_OFFLINE:-}" = 1 ]; then sgnopack="this run does not download it"
    else sgsnap=p/default; sgcfg+=(--config "$sgsnap"); fi
  fi
fi
sgnorm=$sgc; [ ! -f "$sgsnap" ] || sgnorm+=$'\n'$sgsnap # semgrep prefixes rule ids with each local config's directory (the bundled rules, a warm snapshot): sjson strips every one listed
if [ ! -e "$sgc" ]; then
  if [ -z "${REVIEW_SEMGREP_CONFIG:-}" ] && [ "$sgc" = "$here/../templates/semgrep-taint" ]; then skip semgrep "bundled rules missing at $sgc (reinstall the skill)"
  else skip semgrep "REVIEW_SEMGREP_CONFIG must be an existing local path"; fi
elif { [ -z "$only" ] || [ "$only" = semgrep ]; } && have "$sgbin"; then # left out by --only: no row about the pack, no download of it
  sg=() sgwas=$ran sgok=0 sgerr=0 sgzero=0 sgj=() sgb=0 sgrx=0 sgbun=(--config "$sgc"); [ "$lease" != degraded ] || { sgj=(--jobs 1); w1+=" semgrep"; }
  sgn=; while IFS= read -r f; do [ -f "$f" ] || continue; if noise "$f"; then sgn+=$f$'\n'; else sg+=("$f"); fi; done <<<"$files"
  [ -z "$sgn" ] || nskip semgrep "${sgn%$'\n'}"
  # semgrep 1.190.0 reads these rules in 0.8 s as JSON and in 6.6 s as YAML, on every call. So it gets them as JSON, written by the YAML reader in semgrep's own Python (the first line of its script names it).
  # The JSON lives in this run's folder only: a copy kept beside the snapshot could outlive it and hide its new rules. Without a snapshot the pack is fetched once per scan, not once per 200 files. No such Python,
  # no reader or any error: as before.
  IFS= read -r sgpy <"$(type -P "$sgbin")" || sgpy=
  sgpy=${sgpy#'#!'}
  sgjs() { "$sgpy" -I - "$@" 2>/dev/null <<'PY'
import glob, json, sys
from ruamel.yaml import YAML
src, dst = sys.argv[1:]
rules = []
for f in sorted(glob.glob(glob.escape(src) + "/*.yml")) or [src]:
    with open(f, encoding="utf-8") as h: rules += YAML(typ="safe", pure=True).load(h)["rules"]
s = json.dumps({"rules": rules})
with open(dst, "w", encoding="utf-8") as h: h.write(s)
PY
  }
  if [ ${#sg[@]} -gt 0 ] && [ -z "${REVIEW_SEMGREP_CONFIG:-}" ] && [[ $sgpy == /*/python* && -x $sgpy ]]; then
    if sgjs "$sgc" "$td/rules.json"; then sgbun=(--config "$td/rules.json"); sgcfg=("${sgbun[@]}" "${sgcfg[@]:2}"); sgnorm+=$'\n'$td/rules.json; fi
    sgp=
    case $sgsnap in
      /*) sgp=$td/pack.json; sgjs "$sgsnap" "$sgp" || sgp= ;;
      # not with SEMGREP_URL, SEMGREP_APP_URL or SEMGREP_APP_TOKEN set: semgrep asks another server, or gets other rules, than a plain download. -q: nor with what the user's .curlrc adds
      p/default) if [ -n "${SEMGREP_URL:-}${SEMGREP_APP_URL:-}${SEMGREP_APP_TOKEN:-}" ]; then :
        elif sgpx=$(curl -q -fsSL --connect-timeout 5 -m 30 -w '%{http_connect}' https://semgrep.dev/c/p/default -o "$td/pack.yml" 2>/dev/null); then sgp=$td/pack.json; sgjs "$td/pack.yml" "$sgp" || sgp=
        else case $sgpx in 401|403|407) sgcfg=("${sgbun[@]}") sgnopack="a proxy refused the download ($sgpx)" ;; esac; fi ;; # semgrep would ask the same proxy until the time limit ends it
    esac
    [ -z "$sgp" ] || { sgcfg=("${sgbun[@]}" --config "$sgp"); sgnorm+=$'\n'$sgp; }
  fi
  if [ -n "$sgnopack" ] && [ ${#sg[@]} -gt 0 ]; then
    sgfix="warm a local snapshot: bash $here/provision_tools.sh --print"; sgb=1
    echo "review_checks: not run: semgrep p/default pack (no local snapshot, and $sgnopack); bundled rules only ($sgfix)" >&2
    add semgrep "" 0 not-checked "p/default registry pack not run (no local snapshot, and $sgnopack); bundled rules only ($sgfix)"
    nr+="${nr:+, }semgrep p/default pack (no local snapshot)"
  fi
  # sgrun CONFIG...: scan one chunk. sgreg=1 (seen by run_one) while the p/default pack (registry or snapshot) is in CONFIG (4 args, not 2), so its timeout is soft: the loop reruns with the bundled rules.
  sgrun() { local sgreg=${sgsoft:-0}; [ $# -le 2 ] || sgreg=1; run_one semgrep env HOME="$sgh" XDG_CACHE_HOME="$sgh" SEMGREP_USER_HOME="$sgh" SEMGREP_SEND_METRICS=off "$sgbin" ${sgsub[@]+"${sgsub[@]}"} "$@" ${sgj[@]+"${sgj[@]}"} --json --quiet ${sgx[@]+"${sgx[@]}"} -- "${sg[@]:i:200}"; }
  # One call per 200 files: typically a single run, but bounded argv and a timeout that is not shared by everything.
  for ((i = 0; i < ${#sg[@]}; i += 200)); do
    sgr=0; [ ${#sgcfg[@]} -le 2 ] || sgr=1 # the p/default pack (the registry, or the provisioned snapshot standing in for it) is still in this chunk's config
    sgrun "${sgcfg[@]}" || [ "$sgr" = 1 ] || continue
    if [ "$i" = 0 ] && [[ $rc != 0 && $rc != 124 && $rc != 142 && "${sgcfg[*]}" == *"$td/"* ]]; then # this semgrep does not take the JSON: the YAML, as before
      sgbun=(--config "$sgc") sgcfg=(--config "$sgc"); [ "$sgr" = 0 ] || sgcfg+=(--config "$sgsnap")
      sgrun "${sgcfg[@]}" || [ "$sgr" = 1 ] || continue
    fi
    if [ "$sgr" = 1 ] && [ "$rc" = 0 ]; then sgrx=1
    elif [ "$sgr" = 1 ]; then # pack not loaded (error, offline, a bad snapshot, or a proxy that hangs to the timeout): the one report of the gap, then rerun this chunk with the bundled rules alone
      case $rc in 124|142) sgwhy="timeout ${tmo}s" ;; *) sgwhy="exit $rc" ;; esac
      sgfix="warm a local snapshot: bash $here/provision_tools.sh --print"
      echo "review_checks: not run: semgrep p/default pack ($sgwhy); bundled rules only ($sgfix)" >&2
      add semgrep "" 0 not-checked "p/default registry pack not run ($sgwhy); bundled rules only for the affected files ($sgfix)"
      case ", $nr, " in *", semgrep p/default pack ($sgwhy), "*) ;; *) nr+="${nr:+, }semgrep p/default pack ($sgwhy)" ;; esac
      sgb=1; [ "$sgrx" = 1 ] || sgcfg=("${sgbun[@]}") # later chunks skip the pack only while no pack run has succeeded
      sgrun "${sgbun[@]}" || continue
    fi
    scan_ok semgrep || continue
    [ "$sgb" = 0 ] || case " $ran " in *" semgrep(bundled-only) "*) ;; *) ran+=" semgrep(bundled-only)" ;; esac
    e=0; SG_CFG=$sgnorm sjson semgrep "$ans" >"$tsv" || e=$?
    if [ "$e" = 5 ]; then sgzero=$((sgzero + 1)) # a chunk that scanned 0 files: judged after the loop (NOT CHECKED only when no chunk scanned anything)
    elif [ "$e" = 4 ]; then sgerr=$((sgerr + 1)) # errors on every scanned file and no results: nothing usable from this chunk; judged after the loop
    elif [ "$e" = 0 ] || [ "$e" = 3 ]; then
      sgok=1
      while IFS=$'\t' read -r p l r m; do add semgrep "$p" "$l" "$r" "$m"; done <"$tsv"
      # a "(note)" token in ran is a partial scope: the closing line and the record list it apart from a full run. On exit 3 sjson has already printed the partial line (error counts by type and level) and added the not-checked rows read above
      [ "$e" = 0 ] || case " $ran " in *" semgrep(errors) "*) ;; *) ran+=" semgrep(errors)" ;; esac
    else skip semgrep "unparseable output"; fi
  done
  if [ "$sgzero" -gt 0 ] && [ "$sgok" = 0 ] && [ "$sgerr" = 0 ]; then ran=$sgwas; skip semgrep "NOT CHECKED: semgrep scanned 0 files"; fi
  if [ "$sgerr" -gt 0 ] && [ "$sgok" = 1 ]; then # other chunks scanned fine: partial coverage, not a voided tool
    echo "review_checks: partial: semgrep errored with no findings on $sgerr chunk(s) of up to 200 files (those files were not scanned)" >&2
    add semgrep "" 0 not-checked "semgrep errored on $sgerr chunk(s) of up to 200 files; those files were not scanned"
  elif [ "$sgerr" -gt 0 ]; then ran=$sgwas; skip semgrep "scan errored, no findings"; fi
  # Repository rules: the second call over the same files. It only adds rows; a failure or timeout is one not-checked row, and neither touches what the bundled call reported (ran is restored).
  sgbad= sgwas=$ran
  [ -z "$sgrepo" ] || for ((i = 0; i < ${#sg[@]}; i += 200)); do
    e=1; ! sgsoft=1 sgrun --config "$sgrepo" || [ "$rc" != 0 ] || { e=0; SG_CFG=$sgrepo sjson semgrep "$ans" >"$tsv" 2>/dev/null || e=$?; }
    case $e in 0|3) while IFS=$'\t' read -r p l r m; do [ "$r" = not-checked ] || add semgrep "$p" "$l" "repo.$r" "$m"; done <"$tsv" ;; esac
    case $e in 0|5) ;; *) sgbad=1 ;; esac # 5: the repository rules match no language of these files
  done
  # REVIEW_SEMGREP_EXTRA: local rule packs (folders or files, ':' separated), one more call each; like the repository rules they only add rows
  # (ids "ext.<folder>."). Only YAML files with a top-level rules: key load; folders ee, jh and doc (not under the pack's open licence), hidden ones and *.test.yml are left out.
  # sgxr --config FILE...: one call for those rule files. semgrep drops the whole call for one broken file, so a failed call is halved until
  # the broken file stands alone. A timeout is not halved (each half could wait as long).
  sgxr() {
    local e=1 ok=0 h
    ! sgsoft=1 sgrun "$@" || [ "$rc" != 0 ] || ok=1
    if [ "$rc" = 124 ] || [ "$rc" = 142 ]; then xbad="scan failed or was partial"; return; fi
    # ponytail: at most 40 halvings per pack (about 4 broken files among 1000); past that a failed group stays unscanned and is named as partial
    if [ "$ok" = 0 ] && [ $# -gt 2 ] && [ "$sgxn" -lt 40 ]; then sgxn=$((sgxn + 1)); h=$(($# / 4 * 2)); sgxr "${@:1:h}"; sgxr "${@:h+1}"; return; fi
    SG_CFG=$xl sjson semgrep "$ans" >"$tsv" 2>/dev/null && e=0 || e=$? # also after a failed call: semgrep still reports the rules it could read
    case $e in 0|3) while IFS=$'\t' read -r p l r m; do [ "$r" = not-checked ] || add semgrep "$p" "$l" "ext.$xn.$r" "$m"; done <"$tsv" ;; esac
    if [ "$ok" = 0 ] || { [ "$e" != 0 ] && [ "$e" != 5 ]; }; then
      xbad="scan failed or was partial"
      [ $# != 2 ] || case " $xf " in *" ${2##*/} "*) ;; *) xf+=" ${2##*/}" ;; esac
    fi
  }
  IFS=: read -r -d '' -a sgxd <<<"${REVIEW_SEMGREP_EXTRA:-}" || true
  for x in ${sgxd[@]+"${sgxd[@]}"}; do
    x=${x%$'\n'}; [ -n "$x" ] && [ ${#sg[@]} -gt 0 ] || continue
    xn=${x%/}; xn=${xn##*/}; xn=${xn//[^A-Za-z0-9._-]/_}; xc=() xl= xbad=
    while IFS= read -r p; do grep -q '^rules:' "$p" 2>/dev/null && { xc+=(--config "$p"); xl+=$p$'\n'; }; done < <(find -H "$x" \( -name ee -o -name jh -o -name doc -o -name '.?*' \) ! -path "$x" -prune -o -type f \( -name '*.yml' -o -name '*.yaml' \) ! -name '*.test.y*ml' -print 2>/dev/null)
    [ ${#xc[@]} -gt 0 ] || xbad="no rule files at that local path"
    sgxn=0 xf=
    for ((i = 0; i < ${#sg[@]}; i += 200)); do
      [ ${#xc[@]} -eq 0 ] || sgxr "${xc[@]}"
    done
    [ -z "$xf" ] || xbad+=" on: ${xf# }"
    [ -z "$xbad" ] || { add semgrep "" 0 not-checked "extra rule pack $xn did not run completely ($xbad); the bundled rules are not affected"; nr+="${nr:+, }semgrep extra pack $xn"; }
  done
  ran=$sgwas
  [ -z "$sgbad" ] || add semgrep "$sgrepo" 0 not-checked "repository semgrep rules did not run completely; the bundled rules are not affected"
  [ "$sgbin" = semgrep ] || [ ${#sg[@]} = 0 ] || add semgrep "" 0 not-checked "opengrep honours inline ignore comments, so a row such a comment hides is not shown"
  if [ "$sgbin" != semgrep ]; then # name the binary that ran, by exact token (semgrep or semgrep(note)), never a prefix of another name
    set -f; for v in ran failed; do t=; for w in ${!v}; do case $w in semgrep|semgrep\(*) w=opengrep${w#semgrep} ;; esac; t+=" $w"; done; printf -v "$v" %s "$t"; done; set +f
  fi
fi

# World-writable chmod in a Dockerfile RUN (777, a+w, o+w, incl. -R): no installed scanner (hadolint, checkov, trivy) has a rule for it.
while IFS= read -r f; do
  case $f in Dockerfile*|*/Dockerfile*|*.dockerfile) ;; *) continue ;; esac
  [ -f "$f" ] || continue
  [ "$only" != dockerfile-chmod ] || case " $ran " in *" $only "*) ;; *) ran+=" $only" ;; esac # a built-in check: it ran once it read a file, with or without a row
  while IFS=: read -r l _; do add dockerfile-chmod "$f" "$l" world-writable-chmod "RUN makes files world-writable (chmod 777 / a+w / o+w); grant the service user ownership with chown or a narrower mode instead"; done < <(grep -nE '^[[:space:]]*RUN[[:space:]].*chmod[[:space:]]+(-[A-Za-z-]+[[:space:]]+)*(0?[0-7]?[0-7][0-7][2367]|[ugoa]*[oa][ugoa]*[+=][rxXst]*w)([[:space:]]|$|[;&])' "$f" || true)
done <"$td/files"

# trivy: offline against the cached DB (no download); no DB or any crash reads as not-run, never as clean.
# If the vuln+misconfig scan fails (check bundle unreachable in the sandbox), retry secret-only and say so.
if [ -n "$files" ] && have trivy; then
  # --offline-scan stops the DB fetch, not trivy's telemetry ping (check.trivy.dev): opt out by env var, since an older trivy crashes on an unknown flag
  export TRIVY_DISABLE_TELEMETRY=true
  tv=(trivy fs --quiet --format json --skip-version-check --skip-db-update --offline-scan --skip-dirs node_modules,.claude/worktrees,vendor,dist,build,.git,.venv,venv,target)
  # dev dependencies are left out unless asked for (npm, yarn, gradle); dep_scope.py tags the npm and yarn rows. A trivy without the flag scans as before.
  trivy fs --help 2>/dev/null | grep -- --include-dev-deps >/dev/null && tv+=(--include-dev-deps)
  tk=trivy; [ "$lease" != degraded ] || { tv+=(--parallel 1); w1+=" trivy"; }
  # A missing DB stays "not run" (never clean) and prints the one-line warm command.
  # One dir for the scan and the age check: provision_tools.sh --cache trivy-dir (REVIEW_TRIVY_CACHE, TRIVY_CACHE_DIR, else the user cache dir), warm or not.
  tvd=$(bash "$here/provision_tools.sh" --cache trivy-dir 2>/dev/null) || tvd=; trivy_cmd=$(bash "$here/provision_tools.sh" --cache trivy-cmd 2>/dev/null) || trivy_cmd=
  if [ -n "$tvd" ]; then tv+=(--cache-dir "$tvd")
    [ -z "$(find "$tvd" -maxdepth 2 -name trivy.db -size +0 2>/dev/null | head -n1)" ] || stale_db trivy "$tvd" trivy "$trivy_cmd"; fi
  trivy_hint="warm the DB once: ${trivy_cmd:-trivy image --download-db-only} (or bash $here/provision_tools.sh --print)"
  if run_one trivy "${tv[@]}" --scanners vuln,misconfig . && { [ "$rc" = 0 ] || {
    if ! grep -Eqi 'vulnerability db|trivy-db|download.* db( |$)' "$out" && grep -Eqi 'dial |no such host|connection (refused|reset)|unreachable|x509|TLS|failed to download|download.*(bundle|check)|(bundle|check).*download' "$out"; then
      echo "review_checks: trivy: secret-only (misconfig bundle unreachable)" >&2; tk=trivy-secret; ran+=" trivy(secret-only)"
      run_one trivy "${tv[@]}" --skip-check-update --scanners secret .
    fi; }; } && { scan_ok trivy || { grep -qi 'DB' "$out" && { echo "review_checks: trivy: NOT CHECKED, $trivy_hint" >&2; miss trivy "$trivy_hint"; }; false; }; }; then
    if sjson "$tk" "$ans" >"$tsv"; then
      if [ "$tk" = trivy ]; then # covered = lockfiles trivy reported a Target for (a secret-only run covers none)
        while IFS= read -r f; do grep -Fq "\"Target\":\"$f\"" "$ans" || grep -Fq "\"Target\": \"$f\"" "$ans" && cov+="$f"$'\n'; done <<<"$lock_files"
      fi
      while IFS=$'\t' read -r f l r m i; do grep -qxF -- "$f" "$td/files" && add trivy "$f" "$l" "$r" "$m" "$i"; done <"$tsv"
    else skip trivy "unparseable output"; fi
  fi
fi

# Dependency-scan fallback: per lockfile with no osv-scanner/trivy result (DB unreachable, not installed, lease full) -> the
# ecosystem's own audit (opt-in like osv: REVIEW_OSV=1 or REVIEW_OSV_DB_DIR; it queries the registry). The audit runs on a
# copy of the lockfile in an empty temp dir with the public registry and no user/global npmrc, so a repo .npmrc registry or
# credentials are never read; pip-audit gets --no-deps --disable-pip (no resolver, no venv, no target code). The row names
# the tool that ran; a lockfile with no dependency scan at all is a not-checked row, never silent clean.
# npm_config_cache defaults to a per-run dir under that temp dir (a root-owned ~/.npm cache makes npm audit fail EPERM; pnpm keeps its own store/cache-dir, so this covers npm only); an exported value wins.
# ponytail: a temp-dir copy drops workspace context (pnpm-workspace.yaml, -r includes); such audits fail into not-checked.
if [ -n "$lock_files" ]; then
  while IFS= read -r f; do
    ! printf '%s' "$cov" | grep -qxF -- "$f" || continue
    at=(); case ${f##*/} in
      package-lock.json|npm-shrinkwrap.json) at=(npm audit --package-lock-only --json) ;;
      pnpm-lock.yaml) at=(pnpm audit --json) ;;
      requirements*.txt) at=(pip-audit -r "${f##*/}" --no-deps --disable-pip --format json) ;;
    esac
    if [ "${REVIEW_OFFLINE:-}" = 1 ]; then add dep-scan "$f" 0 not-checked "offline: REVIEW_OFFLINE=1, ${at[0]:-registry} audit skipped"
    elif [ ${#at[@]} -eq 0 ]; then add dep-scan "$f" 0 not-checked "no dependency scan ran for this lockfile (no osv-scanner/trivy result and no fallback for its ecosystem)"
    elif [ "${REVIEW_OSV:-}" != 1 ] && [ -z "${REVIEW_OSV_DB_DIR:-}" ]; then add dep-scan "$f" 0 not-checked "no dependency scan ran; set REVIEW_OSV=1 to scan (osv-scanner, else ${at[0]})"
    elif ! command -v "${at[0]}" >/dev/null; then miss "${at[0]}" "install it: dependency-scan fallback for $f"; add dep-scan "$f" 0 not-checked "no dependency scan ran: osv-scanner/trivy gave no result and ${at[0]} is not installed"
    else
      ad=$(mktemp -d "$td/review-aud.XXXXXX"); cp "$f" "$ad/"; [ ! -f "$(dirname "$f")/package.json" ] || cp "$(dirname "$f")/package.json" "$ad/"
      was=$ran ok=0 # stdout only (stderr dropped in the wrapper, so noise cannot break the JSON parse); ran counts only after a good parse
      if run_one "${at[0]}" bash -c 'cd "$1" && shift && exec env npm_config_cache="${npm_config_cache:-$PWD/.npm-cache}" npm_config_userconfig=/dev/null npm_config_globalconfig=/dev/null npm_config_registry=https://registry.npmjs.org/ "$@" 2>/dev/null </dev/null' _ "$ad" "${at[@]}" && scan_ok "${at[0]}" 1 && sjson audit "$out" >"$tsv"; then ok=1; fi
      rm -rf "$ad"
      if [ "$ok" = 1 ]; then
        echo "review_checks: dependency scan: ${at[0]} ran for $f (fallback: osv-scanner/trivy gave no result)" >&2
        while IFS=$'\t' read -r _ l r m; do add "${at[0]}" "$f" "$l" "$r" "$m"; done <"$tsv"
      else ran=$was; add dep-scan "$f" 0 not-checked "no dependency scan ran: ${at[0]} failed or was unreachable"; fi
    fi
  done <<<"$lock_files"
fi

# Tool hub registry: name;flags status;mode;match (ERE on changed files);license class;install hint. One row per routed tool.
# Flags were checked against each tool's official docs (verified) or not (unverified: skipped by default). License class:
# route-only = never bundled, only run when the user installed it (licenses unchecked, so nothing is bundle-ok yet).
hub=(
  'zizmor;verified;batch;^\.github/(workflows/[^/]+|dependabot)\.ya?ml$|(^|/)action\.ya?ml$;route-only;pipx install zizmor' # also audits Dependabot config and action manifests; actionlint reads workflows only
  'actionlint;verified;batch;^\.github/workflows/[^/]+\.ya?ml$;route-only;brew install actionlint'
  'bandit;verified;batch;\.py$;route-only;pipx install bandit'
  'gosec;verified;batch;\.go$;route-only;go install github.com/securego/gosec/v2/cmd/gosec@latest'
  'govulncheck;verified;batch;^go\.mod$;route-only;go install golang.org/x/vuln/cmd/govulncheck@latest' # reachable vulnerabilities only; rows land on go.mod, so only a changed root go.mod triggers it
  'grype;verified;each;(^|/)([^/]*[-_.])?(sbom|bom|cdx|spdx)([-_.][^/]*)?\.json$;route-only;brew install grype'
  'checkov;verified;batch;(^|/)(Dockerfile[^/]*|[^/]+\.tf)$;route-only;pipx install checkov' # one call: a start alone takes 2.5 s, and a setting that a variable's default in another file decides is checked too, if that file is in the review
  'hadolint;verified;each;(^|/)(Dockerfile[^/]*|[^/]+\.dockerfile)$;route-only;brew install hadolint'
  'ruff-security;verified;batch;\.py$;route-only;pipx install ruff' # ruff check --select S (flake8-bandit rules), its own row beside bandit; binary is ruff
  'eslint-security;verified;batch;\.(jsx?|tsx?|mjs|cjs)$;route-only;npm i -D eslint eslint-plugin-security (project-local, never npx)' # only with the project's own eslint config and node_modules/.bin/eslint
  'kics;verified;batch;(^|/)(Dockerfile[^/]*|[^/]+\.(tf|dockerfile|ya?ml))$;route-only;brew install kics' # Dockerfile and .tf always, YAML only as a compose file or with apiVersion: or AWSTemplateFormatVersion:
  'licensee;verified;each;(^|/)([Ll][Ii][Cc][Ee][Nn][CcSs][Ee]|[Cc][Oo][Pp][Yy][Ii][Nn][Gg]|[Nn][Oo][Tt][Ii][Cc][Ee])(\.([Mm][Dd]|[Tt][Xx][Tt]|[Rr][Ss][Tt]))?$;route-only;gem install licensee' # inventory: names the detected license, never a finding
  'syft;verified;each;(^|/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|go\.mod|Cargo\.lock|poetry\.lock|uv\.lock|requirements[^/]*\.txt|composer\.lock|Gemfile\.lock)$;route-only;brew install syft' # inventory: package count on stderr, SBOM kept in $TMPDIR, no finding rows
  'kube-linter;verified;batch;\.ya?ml$;route-only;brew install kube-linter' # only files with apiVersion: and kind: are passed
  'kube-score;verified;batch;\.ya?ml$;route-only;brew install kube-score' # same Kubernetes-manifest filter as kube-linter; rows for critical and warning grades only
  'kubescape;verified;each;\.ya?ml$;route-only;brew install kubescape' # same Kubernetes-manifest filter as kube-linter; one file per run (scan reads only the first target, scaninfo.go GetInputFiles); nsa and cis frameworks from local artifacts only (nsa.json and cis-v1.23-t1.0.1.json in KUBESCAPE_ARTIFACTS); Helm templates are NOT CHECKED
  'retire;verified;batch;\.(m?js|cjs)$;route-only;npm install -g retire' # vulnerable vendored or minified JS libraries; whole tree minus node_modules (not scoped to the changed directories), rows kept for changed files, a row path that is absolute, - or outside the repo is not run; needs REVIEW_RETIRE_JSREPO (a local jsrepository.json)
  'tflint;verified;each;\.tf$;route-only;brew install tflint' # core terraform ruleset only: no `tflint --init`, no module download, so no network
  'staticcheck;verified;batch;\.go$;route-only;brew install staticcheck' # whole module (./...), rows kept for changed files; loads packages, never runs repo code
  'cargo-deny;verified;batch;^Cargo\.lock$;route-only;cargo install cargo-deny --locked' # offline: bans, licenses, sources, plus advisories only when a local advisory DB exists; rows land on Cargo.lock; needs cargo; deny.toml decides what is an error
  'cargo-audit;verified;batch;^Cargo\.lock$;route-only;cargo install cargo-audit --locked' # local advisory DB only (--no-fetch --stale): no DB at CARGO_HOME/advisory-db is NOT CHECKED; rows land on Cargo.lock
  'brakeman;verified;batch;(^|/)(Gemfile(\.lock)?|[^/]+\.(rb|erb))$;route-only;gem install brakeman' # only when the root Gemfile names rails; scans the app, rows kept for changed files
  'mobsfscan;verified;batch;(^|/)(AndroidManifest\.xml|[^/]+\.(java|kt|swift|m|mm|plist))$;route-only;pipx install mobsfscan' # only in a repo with a mobile marker (AndroidManifest.xml, Info.plist, Podfile, project.pbxproj); rows for ERROR and WARNING rules; exit 1 = an ERROR rule matched
  'detect-secrets;verified;batch;.;route-only;pipx install detect-secrets' # changed files only, no baseline, --no-verify (no network); one row per potential secret, the value is never printed
  'bundler-audit;verified;each;(^|/)Gemfile\.lock$;route-only;gem install bundler-audit' # Ruby lockfile vs the LOCAL ruby-advisory-db only (no --update); without a local db the tool would download one, so it is NOT CHECKED instead
  'cfn-lint;verified;batch;\.(ya?ml|json|template)$;route-only;pipx install cfn-lint' # CloudFormation templates only (files naming AWSTemplateFormatVersion); Error and Warning rows, Informational dropped
  'rubocop;verified;batch;\.(rb|rake|gemspec)$|(^|/)(Rakefile|Gemfile|config\.ru)$;route-only;gem install rubocop' # Ruby, Security cops only, built-in default config (the project's .rubocop.yml can require code and is never loaded); no network
  'sobelow;verified;batch;\.(exs?|eex|heex|leex)$;route-only;mix escript.install hex sobelow' # only when the root mix.exs names :phoenix and is unchanged in the diff; scans the whole app (--private: no update check), rows kept for changed files; --exit low makes exit 1 mean findings
  'flawfinder;verified;batch;\.(c|h|cc|cpp|cxx|hpp|hh|hxx)$;route-only;pipx install flawfinder' # C/C++ source, --sarif --quiet, no --error-level: exit 0 whatever it finds, so any other exit is a crash
  'cppcheck;verified;batch;\.(c|h|cc|cpp|cxx|hpp|hh|hxx)$;route-only;brew install cppcheck' # C/C++ source without a project build; --xml-version=2 (written to stderr) --quiet, default checks; no --error-exitcode, so any non-zero exit is a crash
  'devskim;verified;each;\.(c|h|cc|cpp|cs|java|js|jsx|ts|tsx|py|rb|php|go|rs|swift|kt|sh|ps1|sql)$;route-only;dotnet tool install --global Microsoft.CST.DevSkim.CLI' # one file per run (-I takes one path), SARIF to stdout (--file-format sarif is the default), no -E: exit 0 whatever it finds
  'njsscan;verified;batch;\.(jsx?|mjs|cjs)$;route-only;pipx install njsscan' # Node.js source; rows for ERROR and WARNING rules in nodejs and templates; exit 1 = an ERROR rule matched or a file was not scanned
  'psalm;verified;batch;\.php$;route-only;composer global require vimeo/psalm' # taint analysis, whole project per the root psalm.xml, rows kept for changed files; psalm.xml is code: not run when the diff changes it or composer.json
  'cosign;verified;each;(^|/)[^/]+\.(sig|bundle)$|(^|/)\.sigstore(/|$);route-only;brew install cosign' # verify-blob offline, no finding rows: only a .bundle with a cosign.pub beside it or at the root and its signed blob is checked, else NOT CHECKED
  'tfsec;verified;each;\.tf$;route-only;brew install tfsec' # one directory per run (it scans directories, not files): run from the file's directory with --no-module-downloads, SARIF, --soft-fail; only rows for the changed file are kept. Winding down upstream in favour of trivy, still shipped
  'pmd;verified;each;\.java$;route-only;brew install pmd' # one file per run, the built-in category/java/security.xml ruleset only (a project ruleset can name custom classes and is never loaded), --no-cache, SARIF on stdout; exit 4 = violations, 5 = recoverable error (not run)
  'solhint;verified;each;\.sol$;route-only;npm install -g solhint' # one file per run with a throwaway config of solhint:recommended only (a project .solhint.json can load plugins = code and is never read), SARIF on stdout, --disc (no update check)
  'slither;verified;each;\.sol$;route-only;pipx install slither-analyzer' # one file per run, SARIF written to a file, run from the temp dir with an absolute target and --solc-working-dir set to the repo root (so solc still resolves imports there), because crytic-compile, even with --compile-force-framework solc, walks up from its process working directory to a foundry.toml or hardhat config and runs the solc binary that config names (crytic-compile 0.4.2 _locate_framework_root and _configure_solc; observed with slither 0.11.6 and a stub forge: from the repo root a foundry.toml solc = "./evil" runs ./evil, from the temp dir it never does; a temp dir inside the repo, or a framework marker in any ancestor of the temp dir, is NOT CHECKED); SARIF uris, relative to that temp dir, are mapped back to repo paths and only the changed file's rows are kept, by design: a finding slither places in an imported or inherited file, even one this change triggers, is dropped (only that file's own run, as under --full, reports there, and a finding that needs the importing contract may not recur in it), --compile-force-framework solc and --config-file naming an empty {} in the temp dir (else slither loads ./slither.config.json, whose solc, solc_args or compile_custom_build keys run what the repo picks); exit 255 = findings or error, so a non-zero exit with no row is not run; needs solc on PATH (else NOT CHECKED: solc-select would download compilers)
  'scorecard;verified;batch;^\.github/workflows/[^/]+\.ya?ml$;route-only;brew install scorecard' # whole repo, once: --local with only the four offline checks (Vulnerabilities and Fuzzing call api.osv.dev and the oss-fuzz bucket, observed 2026-11-18, so they are never selected; the four ran with every proxy dead on 2026-11-24); a row per check scoring below 10
  'ansible-lint;verified;batch;\.ya?ml$;route-only;pipx install ansible-lint' # only Ansible-looking YAML (roles/tasks/handlers/playbooks paths, or hosts: with tasks:/roles:); --offline (no requirements.yml install, no schema refresh), SARIF
  'skillspector;verified;each;(^|/)SKILL\.md$;route-only;uv tool install git+https://github.com/NVIDIA/skillspector.git' # one SKILL.md per run, static analysis only (--no-llm: file contents never go to an LLM provider), SARIF written to a file; exit 1 = risk score over 50, exit 2 = error
  'snyk-agent-scan;unverified;each;(^|/)(\.mcp\.json|mcp[^/]*\.json|SKILL\.md)$;route-only;uvx snyk-agent-scan'
)
# can_write DIR: makes the folder if it is missing and tries it out: in a sandbox its mode does not tell.
can_write() { local p; { mkdir -p "$1" && p=$(mktemp -d "$1/w.XXXXXX") && rmdir "$p"; } 2>/dev/null; }
# hubcmd TOOL TARGET...: sets cmd (argv), okrc (extra non-crash exit codes) and jf (file the answer lands in: stdout unless set below).
hubcmd() {
  local t=$1; shift; jf=$ans okrc=""
  case $t in
    zizmor) cmd=(zizmor --format=json --offline --no-config --no-ignores --persona=auditor "$@"); okrc="11 12 13 14" ;; # 11-14 = findings (docs.zizmor.sh/usage); auditor persona for self-hosted-runner, sjson drops its other extra rows
    actionlint) cmd=(actionlint -format '{{json .}}' "$@"); okrc="1" ;; # exit 1 = findings, 2 = bad flag, 3 = fatal (actionlint -h; checked against a real run)
    bandit) cmd=(bandit -q -f json --exit-zero --ignore-nosec -s B404 "$@") ;; # -s B404 (import subprocess) flags no data flow; B603, B602, B605 and B607 stay on, and semgrep's taint rule reports untrusted input reaching a command
    gosec) jf=$rep; : >"$rep"; cmd=(env GOPROXY=off gosec -fmt=json -no-fail -out "$rep" ./...) ;;
    # GRYPE_CHECK_FOR_APP_UPDATE=false: grype's own-version check calls toolbox-data.anchore.io even with the DB update off (env var, not a flag: an older grype crashes on an unknown flag)
    govulncheck) cmd=(env GOPROXY=off GOTOOLCHAIN=local govulncheck -format json ./...) ;; # -format json exits 0 even with findings; the vuln DB (vuln.go.dev) is fetched, so an offline run crashes and reads as not run
    grype) cmd=(env GRYPE_DB_AUTO_UPDATE=false GRYPE_CHECK_FOR_APP_UPDATE=false grype "sbom:$1" -o json) ;; # SBOM only: dir: scans the whole tree (unverified for lockfiles)
    # CKV_SKIP_PACKAGE_UPDATE_CHECK=true: --skip-download leaves checkov's own-version lookup (pypi.org) on; env var, not a flag, so an older checkov ignores it
    # Not --quiet: it drops the list of files checkov could not read
    # thread, as on macOS: on Linux it forks, and when a forked process is killed for lack of memory it leaves out that process's findings and exits 0. As one process the call itself fails
    checkov) cmd=(env CKV_SKIP_PACKAGE_UPDATE_CHECK=true CHECKOV_PARALLELIZATION_TYPE=thread checkov -f "$@" -o json --compact --skip-download --soft-fail) ;;
    hadolint) cmd=(hadolint -f json --no-fail "$1") ;;
    scorecard) cmd=(env -u GITHUB_AUTH_TOKEN -u GITHUB_TOKEN -u GH_TOKEN "${nonet[@]}" scorecard --local=. --checks=Binary-Artifacts,Dangerous-Workflow,Token-Permissions,Pinned-Dependencies --format=json) ;; # whole repo (cwd), no token
    ruff-security) cmd=(ruff check --isolated --ignore-noqa --select S --ignore S404 --output-format json --no-cache --exit-zero "$@") ;; # same rule id as bandit's B404 above
    syft) sb=$(mktemp "$td/sbom.XXXXXX"); cmd=(env SYFT_CHECK_FOR_APP_UPDATE=false syft "$1" -o "syft-json=$sb") ;; # the update check phones home; the SBOM outlives the run
    staticcheck) jf=$out; cmd=(env GOPROXY=off GOTOOLCHAIN=local GOFLAGS=-mod=readonly GOWORK=off staticcheck -f json ./...); okrc="1" ;; # exit 1 = a problem found, but also a setup failure (lintcmd/cmd.go): empty output with exit 1 is not run, and a missing module cache fails offline; one JSON object per line; the log is read too, so a warning with no diagnostic is not clean
    # cargo-deny: --offline is global (docs: no network for cargo or cargo-deny; fetch policy Disallow); --format json prints one JSON object per line on stderr (merged into $out); exit is a bitset of failed checks (advisories 1, bans 2, licenses 4, sources 8), so 1-15 are findings, but 1 is also a plain crash: sjson and the guard below need an error diagnostic
    slither) jf=$rep; rm -f "$rep"; printf '{}\n' >"$td/slither.json"; local sp; sp=$(pwd -P); cmd=(bash -c 'cd "$1" && shift && exec "$@"' _ "$td" slither "$sp/${1#./}" --sarif "$rep" --compile-force-framework solc --config-file "$td/slither.json" --solc-working-dir "$sp"); okrc="255" ;; # slither exits -1 (255) on any finding at its default --fail-pedantic and on an error: only a row makes 255 a finding
    skillspector) jf=$rep; : >"$rep"; cmd=(skillspector scan "$1" --no-llm -f sarif -o "$rep"); okrc="1" ;; # exit 1 = score > 50 (README), 2 = error; SARIF-to-file shape unverified: a result with no location is unparseable, never dropped
    cargo-deny) jf=$out; local w=(bans licenses sources); [ -d "${CARGO_HOME:-$HOME/.cargo}/advisory-dbs" ] && w+=(advisories); cmd=(cargo-deny --offline --format json check "${w[@]}"); okrc="1 2 3 4 5 6 7 8 9 10 11 12 13 14 15" ;;
    # cargo-audit: --no-fetch never touches the network, --stale accepts an old local DB; exit 1 = vulnerabilities found (also failure: the guard needs a row), 2 = error; the JSON report goes to stdout
    cargo-audit) cmd=(cargo-audit audit --no-fetch --stale --json --file Cargo.lock --db "${CARGO_HOME:-$HOME/.cargo}/advisory-db"); okrc="1" ;;
    kube-score) cmd=(kube-score score -o json "$@"); okrc="1" ;; # exit 1 = a critical check failed, but also every error: a crash prints no JSON, so sjson turns it into not-run (renderer/json_v2/api.go: top-level array)
    kubescape) jf=$rep.json; : >"$jf"; cmd=(kubescape scan framework nsa,cis-v1.23-t1.0.1 "$1" --format json --output "$jf" --keep-local --logger error --use-artifacts-from "${KUBESCAPE_ARTIFACTS:-$HOME/.kubescape}") ;; # the report path ends in .json because real kubescape appends .json to an --output without it (a bare path would stay empty: not-run); --keep-local: no report to a backend; --use-artifacts-from: offline frameworks, no download; a crash writes no JSON, so sjson turns it into not-run
    retire) jf=$rep; : >"$rep"; cmd=(retire --path . --ignore node_modules --outputformat json --outputpath "$rep" --jsrepo "$REVIEW_RETIRE_JSREPO"); okrc="13" ;; # --jsrepo with a local file: no advisory download; exit 13 = vulnerabilities found (default --exitwith), but the guard below needs a row
    tflint) cmd=(tflint --format=json --no-color --call-module-type=none "--chdir=${1%/*}" "--filter=${1##*/}"); okrc="2" ;; # exit 2 = issues found, 1 = error (cmd/cli.go); no --init: plugins are never downloaded
    kube-linter) cmd=(kube-linter lint --format json "$@"); okrc="1" ;; # exit 1 = lint reports (command.go returns "found N lint errors")
    # the report goes to a fresh dir under $td; --disable-secrets (gitleaks owns secrets); DISABLE_CRASH_REPORT=false stops the only documented phone-home; exit 20-60 = results by severity (docs.kics.io/latest/results)
    kics) mkdir -p "$td/kics"; jf=$td/kics/results.json; okrc="20 30 40 50 60"; kq=(); kr=$(realpath "$(command -v kics)" 2>/dev/null) && [ -n "$kr" ] && kd=$(dirname "$kr")/../share/kics/assets/queries && [ -d "$kd" ] && kq=(-q "$kd") # no realpath: no -q (never a "." path relative to the scanned repo); brew kics exits 126 "unable to find queries" outside its install dir; -q only when the brew share dir exists
      cmd=(env "${nonet[@]}" DISABLE_CRASH_REPORT=false kics scan ${kq[@]+"${kq[@]}"} -p "$(IFS=,; echo "$*")" --no-progress --disable-secrets --report-formats json -o "$td/kics") ;;
    # exit 1 = lint errors; the project's own binary only (never npx, no network); -f json is the built-in formatter
    eslint-security) cmd=(./node_modules/.bin/eslint -f json "$@"); okrc="1" ;;
    licensee) cmd=(licensee detect --json "$1") ;;
    mobsfscan) cmd=(mobsfscan --json "$@"); okrc="1"; can_write "$HOME/.semgrep" || cmd=("${sgenv[@]}" "${cmd[@]}") ;; # its own home where that works: a `pip install --user` copy is found through it. JSON to stdout without -o; exit 1 = an ERROR-severity rule matched (-w would add WARNING; not used)
    detect-secrets) cmd=(detect-secrets scan --no-verify "$@") ;; # explicit files, no baseline; --no-verify turns off the network verification; scan exits 0 whatever it finds, so any other exit is a crash
    flawfinder) cmd=(flawfinder --sarif --quiet "$@") ;;
    cppcheck) jf=$out; cmd=(cppcheck --xml-version=2 --quiet "$@") ;; # XML on stderr
    tfsec) cmd=(bash -c 'cd "$1" && shift && exec "$@"' _ "${1%/*}" tfsec . --format sarif --no-colour --soft-fail --no-module-downloads --exclude-downloaded-modules) ;; # --soft-fail: exit 0 whatever it finds (docs: it suppresses the error code), so any other exit is a crash
    pmd) cmd=(pmd check --no-cache --no-progress -R category/java/security.xml -f sarif -d "$1"); okrc="4" ;; # exit 0 none, 4 violations, 5 recoverable error, 1 exception, 2 usage (PMD CLI reference); a non-zero exit with no row is never clean (guard below)
    solhint) printf '{"extends":"solhint:recommended"}\n' >"$td/solhint.json"; cmd=(solhint --config "$td/solhint.json" -f sarif --noPoster --disc "$1"); okrc="1" ;; # exit codes are not documented on the README: a non-zero exit with no row is never clean (guard below)
    ansible-lint) cmd=(ansible-lint --offline --nocolor -q -f sarif "$@"); okrc="1 2" # exit codes are not documented: a non-zero exit with no row is never clean (guard below)
      # Where its home folder cannot be written to, it gets one of this run, with links to what is installed in the real one. Elsewhere nothing changes.
      local ah=${ANSIBLE_HOME:-$HOME/.ansible} d have lc=C.UTF-8
      # ansible stops unless the character set is UTF-8 (LC_ALL=C of the organisation audit, a container without a language setting)
      case $(locale charmap 2>/dev/null || true) in UTF-8) ;; *)
        have=$(locale -a 2>/dev/null || true)
        for d in C.UTF-8 C.utf8 en_US.UTF-8 en_US.utf8; do ! grep -qxF "$d" <<<"$have" || { lc=$d; break; }; done
        cmd=(env LC_ALL="$lc" "${cmd[@]}") ;;
      esac
      if [[ $ah = /* ]] && ! can_write "$ah/tmp"; then # ansible itself reads a leading ~; here it would make a folder of that name in the project
        mkdir -p "$td/ansible"
        for d in collections roles plugins; do [ ! -e "$ah/$d" ] || ln -sfn "$ah/$d" "$td/ansible/$d"; done
        cmd=(env ANSIBLE_HOME="$td/ansible" "${cmd[@]}")
      fi ;;
    devskim) cmd=(devskim analyze --source-code "$@" --file-format sarif) ;;
    njsscan) cmd=("${sgenv[@]}" njsscan --json "$@"); okrc="1" ;; # njsscan drives semgrep: same sandboxed HOME and no metrics as the semgrep call; JSON to stdout without -o; exit 1 = an ERROR rule matched or errors (-w would add WARNING; not used)
    bundler-audit) cmd=(bundle-audit check "${1%/*}" --gemfile-lock "${1##*/}" --format json); okrc="1" ;; # exit 1 = vulnerable (cli.rb `exit(1) if report.vulnerable?`) but also every error: a crash prints no JSON, so sjson makes it not-run
    cfn-lint) cmd=(cfn-lint --format json -- "$@"); okrc="2 4 6 8 10 12 14" ;; # exit = bitwise OR of 2 error, 4 warning, 8 informational (documented); anything else is a crash
    rubocop) cmd=(rubocop --force-default-config --fail-level fatal --format json --cache false -- "$@") ;; # all cops run (a --only Security run would hide Lint/Syntax); sjson keeps Security/* rows and turns an error or fatal offense into not-run; exit 0 clean, 1 offenses at or above --fail-level (only fatal here, so 1 is never a valid run), 2 abnormal end (CLI reference); --force-default-config, --fail-level fatal, --cache false and explicit files bypassing AllCops Exclude are unverified: an unsupported flag exits 2 (not run) and the inspected-count check below makes any skipped file not-run
    sobelow) cmd=(sobelow --format json --private --exit low); okrc="1" ;; # JSON to stdout; exit 1 = at least one finding (Sobelow.exit_with_status), not-Phoenix text exits 0 with no JSON
    psalm) cmd=(psalm --taint-analysis --output-format=json --no-cache --no-progress); okrc="2" ;; # exit 0 clean, 2 issues found, 1 problem running (psalm docs)
    brakeman) cmd=(brakeman -q --no-pager -f json --no-exit-on-warn --no-exit-on-error) ;; # scans the cwd app; the flags keep findings and scan errors from changing the exit code
  esac
}
while IFS=';' read -r hn hs hm hre _ hh; do
  [ "$hn" != scorecard ] || [ "${REVIEW_SCORECARD:-0}" != 1 ] || continue # the opt-in REVIEW_SCORECARD route below emits the same tool and rules
  hf=$(changed "$hre"); [ -n "$hf" ] || continue
  if [ "$hn" = govulncheck ] && [ "${REVIEW_OFFLINE:-}" = 1 ]; then add govulncheck "" 0 not-checked "offline: REVIEW_OFFLINE=1, vuln DB fetch skipped"; continue; fi
  case $hn in bandit|ruff-security)
    hfn=$(printf '%s\n' "$hf" | while IFS= read -r f; do noise "$f" && printf '%s\n' "$f"; done || true)
    if [ -n "$hfn" ]; then
      nskip "$hn" "$hfn"
      hf=$(printf '%s\n' "$hf" | grep -vxFf <(printf '%s\n' "$hfn") || true); [ -n "$hf" ] || continue
    fi ;;
  esac
  # Helm chart templates are not plain manifests and the hub does not render charts: named as unchecked surface, never dropped silently
  if [ "$hn" = kubescape ] && grep -qE '(^|/)templates/' <<<"$hf"; then echo "NOT CHECKED: kubescape (Helm chart templates are not rendered by the hub)" >&2; add kubescape "" 0 not-checked "Helm chart templates are not rendered by the hub"; fi
  case $hn in
    kube-linter|kube-score|kubescape) hf=$(printf '%s\n' "$hf" | while IFS= read -r f; do [[ $f == templates/* || $f == */templates/* || $f == kustomization.y*ml || $f == */kustomization.y*ml ]] && continue; grep -qE '^apiVersion:' -- "$f" && grep -qE '^kind:' -- "$f" && printf '%s\n' "$f"; done || true) ;; # Kubernetes manifests only (Helm templates and kustomization files are not plain manifests)
    eslint-security) { compgen -G 'eslint.config.*' || compgen -G '.eslintrc*' || grep -qs '"eslintConfig"' package.json; } >/dev/null 2>&1 || hf= # no config of its own: not routed
      # a config that names no security plugin cannot produce security rows: not checked, never a run with 0 rows
      if [ -n "$hf" ] && ! { cf=$(ls -d eslint.config.* .eslintrc* 2>/dev/null) || true; [ -n "$cf" ] || cf=package.json; cat -- $cf 2>/dev/null; } | grep -qiE 'security|no-unsanitized|plugin:regexp|eslint-plugin-regexp'; then echo "NOT CHECKED: eslint-security (the eslint config names no security plugin)" >&2; add "$hn" "" 0 not-checked "the eslint config names no security plugin"; hf=; fi
      # the config is code: a diff that changes it (or package.json) must not run it
      if [ -n "$hf" ] && [ "$full" = 0 ] && [ -n "$(changed '(^|/)(eslint\.config\.[cm]?[jt]s|\.eslintrc[^/]*|package\.json)$')" ]; then echo "NOT CHECKED: eslint-security (eslint config or package.json changed in this diff: its config is code, not run)" >&2; add "$hn" "" 0 not-checked "eslint config or package.json changed in this diff: not run"; hf=; fi ;;
    kics) compose_re='^(docker-)?compose([._-].*)?\.ya?ml$' # a compose file has no header line to go by
      hf=$(printf '%s\n' "$hf" | while IFS= read -r f; do [[ ($f == *.yaml || $f == *.yml) && ! ${f##*/} =~ $compose_re ]] && { grep -qE '^(apiVersion:|AWSTemplateFormatVersion:)' -- "$f" || continue; }; printf '%s\n' "$f"; done || true)
      # -p takes a comma list: a name with a comma cannot be passed, so it is named as unchecked surface instead of dropped
      kc=$(printf '%s\n' "$hf" | grep -c , || true)
      if [ "$kc" -gt 0 ]; then echo "NOT CHECKED: kics ($kc file name(s) with a comma not scanned)" >&2; add kics "" 0 not-checked "$kc file name(s) with a comma not scanned"; hf=$(printf '%s\n' "$hf" | grep -v , || true); fi ;;
    cfn-lint) hf=$(printf '%s\n' "$hf" | while IFS= read -r f; do grep -qF 'AWSTemplateFormatVersion' -- "$f" && printf '%s\n' "$f"; done || true) ;; # CloudFormation templates only
    bundler-audit) [ -n "$(ls -A "${BUNDLER_AUDIT_DB:-${HOME:-/nonexistent}/.local/share/ruby-advisory-db}" 2>/dev/null)" ] || { echo "NOT CHECKED: bundler-audit (no local ruby-advisory-db; it would download one)" >&2; add "$hn" "" 0 not-checked "no local ruby-advisory-db: bundler-audit would download one"; hf=; } ;;
    mobsfscan) grep -qE '(^|/)(AndroidManifest\.xml|Info\.plist|Podfile|project\.pbxproj)$' <<<"$(git ls-files)" || hf= ;; # no mobile project: not routed. Here-string, not a pipe: grep -q's early exit SIGPIPEs git ls-files (141) under pipefail on a large repo, which would read as no marker
    sobelow) grep -qF '{:phoenix,' mix.exs 2>/dev/null || hf= ;; # no Phoenix app at the root: not routed (Sobelow prints text and exits 0 there)
    ansible-lint) hf=$(printf '%s\n' "$hf" | while IFS= read -r f; do [[ $f == roles/* || $f == */roles/* || $f == tasks/* || $f == */tasks/* || $f == handlers/* || $f == */handlers/* || $f == playbooks/* || $f == */playbooks/* ]] || { grep -qE '^[[:space:]-]*hosts:' -- "$f" && grep -qE '^[[:space:]]*(tasks|roles|pre_tasks|post_tasks):' -- "$f"; } && printf '%s\n' "$f"; done || true) ;; # Ansible content only
    brakeman) grep -qiE "^[[:space:]]*gem[[:space:]]+['\"]rails['\"]" Gemfile 2>/dev/null || hf= ;;
  esac
  [ -n "$hf" ] || continue
  [ "$hs" != verified ] || case $hn in syft|licensee|detect-secrets|njsscan|sobelow|flawfinder|cppcheck|devskim|kubescape|retire|tfsec|ansible-lint|pmd|solhint|slither|skillspector) ;; *) wired+=" $hn" ;; esac # syft and licensee are inventories, not scanners: never wired or ran; detect-secrets (matches every file) and njsscan are wired only once installed (below), as provision_tools.sh does not install them, so a missing one is NOT CHECKED, never "fixable"
  nc() { echo "NOT CHECKED: $hn ($1)" >&2; add "$hn" "" 0 not-checked "$1"; }
  if [ "$hs" != verified ]; then nc "$hs flags: skipped by default"; continue; fi
  hb=$hn; [ "$hn" != ruff-security ] || hb=ruff; [ "$hn" != bundler-audit ] || hb=bundle-audit; [ "$hn" != eslint-security ] || hb=./node_modules/.bin/eslint
  command -v "$hb" >/dev/null || { nc "install: $hh"; missing+=" $hn"; miss "$hn" "install: $hh"; continue; }
  [ "$hn" != slither ] || { command -v solc >/dev/null && tmo=5 tlim solc --version >/dev/null 2>&1; } || { nc "no working solc on PATH (a solc-select shim with no compiler installed would download one)"; continue; }
  [ "$hn" != slither ] || case "$(cd "$td" && pwd -P)/" in "$(pwd -P)"/*) nc "the temp dir is inside the repository, so crytic-compile would read the repository's foundry or hardhat config from slither's working directory"; continue ;; esac
  # crytic-compile walks every ancestor of slither's working directory up to / and builds with the first framework it detects (a shared /tmp
  # when TMPDIR is unset): any marker of a directory-detected platform in crytic-compile 0.4.2's platform/*.py is_supported is NOT CHECKED
  if [ "$hn" = slither ]; then ad=$(cd "$td" && pwd -P) cm=
    while [ -z "$cm" ]; do
      for mk in foundry.toml hardhat.config.js hardhat.config.ts hardhat.config.cjs buidler.config.js buidler.config.ts truffle.js truffle-config.js embark.json brownie-config.json brownie-config.yaml brownie-config.yml waffle.json .waffle.json; do [ ! -e "$ad/$mk" ] || cm=$mk; done
      ! grep -qs 'dapp ' "$ad/Makefile" || cm="a Makefile naming dapp"
      ! grep -qsE 'etherlime|ethereum-waffle' "$ad/package.json" || cm="a package.json naming etherlime or ethereum-waffle"
      case ${ad##*/} in *_export.json|*_export_archive.json) cm="a directory named *_export.json" ;; esac # standard and archive match the directory name itself
      [ -n "$ad" ] || break; ad=${ad%/*}
    done
    [ -z "$cm" ] || { nc "a crytic-compile framework marker ($cm) is in an ancestor of the temp dir, so slither would build with that framework's config"; continue; }
  fi
  hubtool=$hn
  case $hn in detect-secrets|njsscan|sobelow|flawfinder|cppcheck|devskim|tfsec|ansible-lint|pmd|solhint|slither|skillspector) wired+=" $hn" ;; esac
  if [ "$hn" = rubocop ] && [ "$full" = 0 ] && [ -n "$(changed '(^|/)\.rubocop[^/]*\.yml$')" ]; then nc ".rubocop*.yml changed in this diff: its config can require code, not run"; continue; fi
  if [ "$hn" = sobelow ] && [ "$full" = 0 ] && [ -n "$(changed '(^|/)(mix\.exs|\.sobelow-conf)$')" ]; then nc "mix.exs or .sobelow-conf changed in this diff: its config is code, not run"; continue; fi
  # checkov reads .checkov.yaml or .checkov.yml from its working directory (the repo root), and its external-checks-dir runs Python from the repo:
  # project code, the same class as REVIEW_TEST_CMD, so with such a file checkov runs only when REVIEW_TEST_CMD is set (any mode, --full too).
  if [ "$hn" = checkov ] && [ -z "${REVIEW_TEST_CMD:-}" ] && { [ -e .checkov.yaml ] || [ -e .checkov.yml ]; }; then nc "a .checkov.yaml or .checkov.yml in the repo root can load Python checks (external-checks-dir); set REVIEW_TEST_CMD to run it"; continue; fi
  # zizmor, actionlint, bandit, hadolint and scorecard (four offline local checks) are light static checks, so they are intentionally unleased (scorecard still runs under the per-tool timeout via run_one/tbox).
  case $hn in grype|checkov|gosec|govulncheck|staticcheck|kics) lease_take || { skip "$hn" "heavy lease full"; continue; } ;; esac
  case $hn in gosec|govulncheck|staticcheck) [ -f go.mod ] || { nc "no go.mod at repo root"; continue; } ;; esac
  case $hn in govulncheck|staticcheck) command -v go >/dev/null || { nc "go toolchain missing"; continue; } ;; esac
  if [ "$hn" = ansible-lint ] && [ "$full" = 0 ] && [ -n "$(changed '(^|/)(\.ansible-lint(\.ya?ml)?|ansible\.cfg)$')" ]; then nc ".ansible-lint or ansible.cfg changed in this diff: its config is code, not run"; continue; fi
  ka=${KUBESCAPE_ARTIFACTS:-$HOME/.kubescape}
  [ "$hn" != kubescape ] || { [ -f "$ka/nsa.json" ] && [ -f "$ka/cis-v1.23-t1.0.1.json" ]; } || { nc "no local nsa.json and cis-v1.23-t1.0.1.json in ${KUBESCAPE_ARTIFACTS:-~/.kubescape} (kubescape download artifacts; never fetched)"; continue; }
  [ "$hn" != retire ] || [ -f "${REVIEW_RETIRE_JSREPO:-}" ] || { nc "REVIEW_RETIRE_JSREPO names no local jsrepository.json (never fetched)"; continue; }
  case $hn in kubescape|retire) wired+=" $hn" ;; esac # wired only once every gate above passed
  case $hn in cargo-deny) command -v cargo >/dev/null || { nc "cargo toolchain missing"; continue; } ;; cargo-audit) [ -d "${CARGO_HOME:-$HOME/.cargo}/advisory-db" ] || { nc "no local advisory DB at ${CARGO_HOME:-~/.cargo}/advisory-db (never fetched)"; continue; } ;; esac
  if [ "$hn" = psalm ]; then
    [ -f psalm.xml ] || [ -f psalm.xml.dist ] || { nc "no psalm.xml at repo root"; continue; }
    [ "$full" != 0 ] || [ -z "$(changed '(^|/)(psalm\.xml(\.dist)?|composer\.json)$')" ] || { nc "psalm.xml or composer.json changed in this diff: its config is code, not run"; continue; }
  fi
  # eslint (eslint.config.js, its plugins, the repo-local binary), psalm (psalm.xml plugins and autoloader) and ansible-lint with a project config
  # (rulesdir loads Python rules) execute project code: the same class as REVIEW_TEST_CMD and a repo-local tsc, so they run only when it is set.
  # The diff guards above cannot see a config's imports or a committed node_modules/.bin/eslint (XRE drops node_modules), and --full skips them.
  case $hn in eslint-security|psalm) pcode=$hn ;; ansible-lint) pcode=; for acf in .ansible-lint .ansible-lint.yml .ansible-lint.yaml .config/ansible-lint.yml .config/ansible-lint.yaml ansible.cfg; do [ ! -e "$acf" ] || pcode=$acf; done ;; *) pcode= ;; esac
  [ -z "$pcode" ] || [ -n "${REVIEW_TEST_CMD:-}" ] || { nc "it executes project code (its config and plugins); set REVIEW_TEST_CMD to run it"; continue; }
  targets=()
  if [ "$hm" = batch ]; then while IFS= read -r f; do targets+=("./$f"); done <<<"$hf"; fi
  # ponytail: batch tools get every matching file in one call (argv/timeout ceiling); chunk like semgrep if it bites.
  # One call for all files loses them all when one crashes it, runs into the time limit or spoils the answer (not readable, or a row that names none of the files). So such a call is redone file by file. A single file has its own call only.
  # Checkov fills in variables from the other files of a folder, and leaves out a resource whose count is then 0, though a .tfvars file or a module call can
  # switch it on. So each Terraform file also goes in as a copy alone in its folder: what it shows on its own is never lost.
  if [ "$hn" = checkov ] && [ ${#targets[@]} = 1 ]; then hm=each
  elif [ "$hn" = checkov ]; then
    n=0; while IFS= read -r f; do
      [[ $f == *.tf ]] || continue
      n=$((n + 1)); d=$td/alone/$n/$f; targets+=("$d"); { mkdir -p "${d%/*}" && cp "./$f" "$d"; } 2>/dev/null || hm=each
    done <<<"$hf"
    hubcmd checkov "${targets[@]}"; skq=1; printf '%s\n' "$hf" . >"$td/hf" # ".": the not-checked row
    { [ "$hm" = batch ] && run_one checkov "${cmd[@]}" && scan_ok checkov && { HYG_COUNT=/dev/null SL_CWD=$td sjson checkov "$ans" >"$tsv" 2>/dev/null || case $? in 3) ;; 4) : >"$tsv" ;; *) false ;; esac; } &&
      LC_ALL=C awk -F'\t' 'NR==FNR {o[$0]; next} !($1 in o) {exit 1}' "$td/hf" "$tsv"; } || hm=each
    skq=
  fi
  while IFS= read -r f; do
    if [ "$hn" = cosign ]; then # offline verify-blob (--insecure-ignore-tlog and --offline=true: no transparency-log lookup; key plus bundle needs no TUF fetch); a pass proves the bundle matches a key kept in the repo, not who owns that key
      ck=; for k in "${f%/*}/cosign.pub" cosign.pub; do [ -f "$k" ] && { ck=$k; break; }; done; bl=${f%.bundle}
      if [[ $f != *.bundle ]]; then nc "$f: only a .bundle is verified offline (raw signatures and attestations are not)"
      elif [ -z "$ck" ]; then nc "$f: no cosign.pub beside it or at the repo root"
      elif [ ! -f "$bl" ]; then nc "$f: signed file $bl is missing"
      elif run_one cosign cosign verify-blob --key "./$ck" --bundle "./$f" --insecure-ignore-tlog=true --offline=true "./$bl"; then
        # cosign gives one exit code for a bad signature and for an error: both are not run, never clean; empty output is not run either
        if [ "$rc" != 0 ]; then skip cosign "$f: verify-blob exit $rc (a bad signature and an error look alike)"
        elif ! grep -q '[^[:space:]]' "$out"; then skip cosign "$f: verify-blob printed nothing"
        else case " $ran " in *" cosign "*) ;; *) ran+=" cosign" ;; esac; echo "review_checks: cosign verify-blob OK for $f against $ck (offline, transparency log not checked)" >&2; fi
      fi
      continue
    fi
    # tflint reads .tflint.hcl or .tflint.json in its --chdir directory; plugin_dir and enabled plugins there (or ./.tflint.d/plugins) name binaries it runs
    if [ "$hn" = tflint ] && [ -z "${REVIEW_TEST_CMD:-}" ]; then
      tfd=${f%/*}; [ "$tfd" != "$f" ] || tfd=.
      if [ -e "$tfd/.tflint.hcl" ] || [ -e "$tfd/.tflint.json" ] || [ -e "$tfd/.tflint.d" ]; then nc "$f: a .tflint.hcl, .tflint.json or .tflint.d beside it can load plugin binaries; set REVIEW_TEST_CMD to run it"; continue; fi
    fi
    # solhint 6.x throws RangeError (exit 255, no output) on a file outside its cwd, so the canary runs from $td
    if [ "$hn" = solhint ]; then # canary: the config's `extends` value is unverified, so a config that loads no rules would read as clean; the throwaway tx.origin contract must raise avoid-tx-origin first
      hubcmd solhint canary.sol; cmd=(bash -c 'cd "$1" && shift && exec "$@"' _ "$td" "${cmd[@]}"); printf 'pragma solidity ^0.8.0;\ncontract C { function f() public view returns (bool) { return tx.origin == msg.sender; } }\n' >"$td/canary.sol"
      run_one solhint "${cmd[@]}" || continue
      grep -qE '"ruleId"[[:space:]]*:[[:space:]]*"avoid-tx-origin"' "$out" || { skip solhint "canary: the throwaway config raised no avoid-tx-origin row, so its rules may not be loaded"; continue; }
    fi
    if [ "$hn" = psalm ]; then hubcmd psalm; elif [ "$hm" = batch ]; then hubcmd "$hn" "${targets[@]}"; else
      hubcmd "$hn" "./$f"
    fi
    if [ "$hn $hm" != "checkov batch" ]; then # the one checkov call has run above
      run_one "$hn" "${cmd[@]}" || { [ "$hm" = batch ] && break; continue; }
      scan_ok "$hn" $okrc || { [ "$hm" = batch ] && break; continue; }
    fi
    if [ "$hn" = licensee ]; then # inventory only: name the detected license, never a finding row
      if n=$(python3 -I -c 'import json,sys;s=open(sys.argv[1]).read();print(",".join(str(l["spdx_id"]) for l in json.JSONDecoder().raw_decode(s[s.index("{"):])[0]["licenses"]) or "none")' "$jf" 2>/dev/null); then
        echo "review_checks: license inventory (not a scan): licensee detected $(printf %s "$n" | tr -cd 'A-Za-z0-9.+,_-') in $f" >&2
      else skip licensee "unparseable output"; fi
      continue
    fi
    if [ "$hn" = syft ]; then # inventory only: count packages, never a finding row
      if n=$(python3 -I -c 'import json,sys;print(len(json.load(open(sys.argv[1]))["artifacts"]))' "$sb" 2>/dev/null) && ks=$(mktemp "${TMPDIR:-/tmp}/review_sbom.XXXXXX") && cat "$sb" >"$ks"; then
        echo "review_checks: SBOM inventory (not a vulnerability scan): syft listed $n packages in $f (SBOM: $ks)" >&2; ks=
      else rm -f "${ks:-}"; ks=; skip syft "unparseable output"; fi
      continue
    fi
    # --soft-fail hides tfsec's exit, so an HCL parse failure can leave an empty SARIF: any non-JSON stderr line that names an error is not run (unverified wording: tfsec's real parse-error text was not fetched)
    if [ "$hn" = tfsec ] && grep -qiE 'error|fail|cannot|unable|invalid|panic' <<<"$(grep -v '^[[:space:]]*[][{},"]' "$out" || true)"; then skip tfsec "$f: tfsec reported an error on stderr; the scan may be incomplete"; continue; fi
    [ "$hn" != staticcheck ] || [ "$rc" = 0 ] || grep -q '[^[:space:]]' "$jf" || { skip staticcheck "exit $rc with no output"; break; } # exit 1 and nothing printed is a setup failure, not a clean run
    # rubocop may skip an explicit file (excludes, unparseable): its inspected count must equal the files passed, else findings may be missing
    if [ "$hn" = rubocop ] && ! python3 -I -c 'import json,sys;sys.exit(0 if json.load(open(sys.argv[1]))["summary"]["inspected_file_count"]==int(sys.argv[2]) else 1)' "$jf" "$(printf '%s\n' "$hf" | grep -c .)" 2>/dev/null; then skip rubocop "inspected file count differs from the changed Ruby files"; break; fi
    # a failing exit with no row is a crash (cargo-deny exit 1 is also its advisories bit): not a finding, never clean
    se=0; SL_CWD=$td GOSEC_LOG=$out sjson "$hn" "$jf" >"$tsv" || se=$?
    if [ "$se" = 3 ] || { [ "$se" = 0 ] && case $hn in cargo-deny|cargo-audit|mobsfscan|retire|ansible-lint|pmd|solhint|slither|skillspector) [ "$rc" = 0 ] || [ -s "$tsv" ] ;; rubocop) [ "$rc" = 0 ] ;; sobelow|bundler-audit) case "$([ "$rc" = 0 ] && echo z)$([ -s "$tsv" ] && echo r)" in z|r) ;; *) false ;; esac ;; njsscan) if [ "$rc" = 0 ]; then ! grep -q $'^[^\t]*\t[^\t]*\t[^\t]*\tERROR: ' "$tsv"; else grep -q $'^[^\t]*\t[^\t]*\t[^\t]*\tERROR: ' "$tsv"; fi ;; psalm) case "$([ "$rc" = 0 ] && echo z)$([ -s "$tsv" ] && echo r)" in z|r) ;; *) false ;; esac ;; esac; }; then
      if [ "$se" = 3 ]; then ran+=" $hn(errors)"; nr+="${nr:+, }$hn files not read (see the not-checked row)" # half read: never listed as a full run
      else case " $ran " in *" $hn "*) ;; *) ran+=" $hn" ;; esac; fi
      if [ "$hm" = batch ]; then
        printf '%s\n' "$hf" >"$td/hf"; nraw=0 nout=0
        while IFS=$'\t' read -r p l r m; do
          nraw=$((nraw + 1)); grep -qxF -- "$p" "$td/hf" || [ "$hn" = scorecard ] || [ "$r" = not-checked ] || continue
          nout=$((nout + 1)); add "$hn" "$p" "$l" "$r" "$m"
        done <"$tsv"
        # A tool given explicit files reports only those, so a row for any other file means the paths do not line up and findings may be lost:
        # name it instead of reading as clean. gosec and brakeman scan the whole project and legitimately report files outside the changed list.
        case $hn in gosec|brakeman|staticcheck|psalm|sobelow|retire|scorecard) ;; *) [ "$nraw" = "$nout" ] || skip "$hn" "$((nraw - nout)) of $nraw rows named a file outside the scanned list; findings may be missing" ;; esac
      else
        if [ "$hn" = kubescape ]; then # one target per run: every row path (relative to the scan root, or to the repo) must map back to it
          bad=$(while IFS=$'\t' read -r p _; do p=${p#./}; [ "$p" = "$f" ] || [ "$p" = "${f##*/}" ] || echo x; done <"$tsv")
          [ -z "$bad" ] || { skip kubescape "$f: a row path does not map back to the scanned file"; continue; }
        fi
        if [ "$hn" = tfsec ]; then # rows are relative to the scanned directory and cover its other files: keep only the changed file's; a row path that maps to nothing is dropped (ponytail: an unexpected path form loses rows, check the SARIF uri if tfsec output changes)
          d=${f%/*}; [ "$d" != "$f" ] || d=.
          # a path that is absolute outside the repo or climbs out with ../ cannot belong to the scanned directory: fail closed, never a false clean
          unm=$(while IFS=$'\t' read -r p _; do p=${p#"$PWD"/}; p=${p#./}; case $p in (/*|..|../*|*/../*) echo x ;; esac; done <"$tsv" | wc -l | tr -d '[:space:]')
          [ "$unm" = 0 ] || { skip tfsec "$f: $unm row(s) with a path outside the scanned directory; findings may be missing"; continue; }
          while IFS=$'\t' read -r p l r m; do p=${p#"$PWD"/}; p=${p#./}; [ "$d" = . ] || p=$d/$p; [ "$p" != "$f" ] || add tfsec "$f" "$l" "$r" "$m"; done <"$tsv"
        elif [ "$hn" = slither ]; then # sjson mapped each uri to a repo path: keep the changed file's rows (others name files it imports); a path outside the repo means the mapping is off: fail closed, never a false clean
          unm=$(while IFS=$'\t' read -r p _; do case $p in (/*|..|../*) echo x ;; esac; done <"$tsv" | wc -l | tr -d '[:space:]')
          [ "$unm" = 0 ] || { skip slither "$f: $unm row(s) with a path outside the repository; findings may be missing"; continue; }
          while IFS=$'\t' read -r p l r m; do [ "$p" != "$f" ] || add slither "$f" "$l" "$r" "$m"; done <"$tsv"
        else
          while IFS=$'\t' read -r _ l r m; do add "$hn" "$f" "$l" "$r" "$m"; done <"$tsv"
        fi
      fi
    elif [ "$se" = 4 ]; then add "$hn" . 0 not-checked "$(cat "$tsv")"; skip "$hn" "$([ "$hn" = checkov ] && echo unparseable || echo could not read) files (named in its other not-checked row) and found nothing" # file names come from the project: the closing line gets fixed words only
    elif case $hn in ansible-lint|pmd|solhint|slither|skillspector) [ "$rc" != 0 ] ;; *) false ;; esac; then skip "$hn" "exit $rc with no row, or unparseable output"
    else skip "$hn" "unparseable output"; fi
    [ "$hm" != batch ] || break
  done <<<"$([ "$hm" = batch ] && echo x || printf '%s\n' "$hf")"
done < <(printf '%s\n' "${hub[@]}")
hubtool=

# Posture and DAST routes (opt-in env, never file-matched). Missing tool = NOT CHECKED; a crash or unparseable output = not run, never clean.
# REVIEW_SCORECARD=1: OpenSSF scorecard (needs GITHUB_TOKEN and network); rows for checks scoring 0-4 (-1 = inconclusive, ignored).
# REVIEW_DAST_URL: nuclei (conservative, not passive: an info/low http allowlist, no interactsh) and ZAP baseline (zap-baseline.py, else the docker image) against ONE
# localhost target; any other host is refused unless REVIEW_DAST_ALLOW_REMOTE=1. Network and consent notes: references/tool-hub.md.
# pjson KIND FILE: tab rows "file line rule message"; rc 3 on wrong-shape or unparseable output.
pjson() {
  python3 -I - "$@" <<'PY' || return 3
import json, sys
k, f = sys.argv[1:]
try:
    t = open(f, encoding="utf-8", errors="replace").read()
    if k == "scorecard":
        cs = json.loads(t)["checks"]
        if not cs or all(c["score"] == -1 for c in cs): sys.exit(3)  # no check concluded: not a clean score
        rows = [(".", 0, "scorecard-" + c["name"], f"score {c['score']}/10: {c.get('reason', '')}") for c in cs if 0 <= c["score"] < 5]
    elif k == "nuclei":  # JSONL: one finding per line; a non-JSON line is a failure, not noise
        rows = []
        for ln in filter(None, (x.strip() for x in t.splitlines())):
            d = json.loads(ln)
            if d["info"]["severity"] != "info": rows.append((d["matched-at"], 0, d["template-id"], f"{d['info']['severity']}: {d['info']['name']}"))  # info = technology fingerprint, not a finding
    else:  # zap
        rows = [(i.get("uri", "."), 0, "zap-" + a["pluginid"], f"{a['riskdesc']}: {a['alert']}") for s in json.loads(t)["site"] for a in s["alerts"] for i in (a.get("instances") or [{}])[:3]]
except Exception:
    sys.exit(3)
for r in rows: print("\t".join(str(x).replace("\t", " ").replace("\n", " ") for x in r))
PY
}
# prun TOOL JSONFILE KIND CMD...: run one opt-in tool (stderr dropped so logs never corrupt the JSON) and land its rows.
prun() {
  local pt=$1 pf=$2 pk=$3; shift 3; hubtool=$pt
  [ "$pk" = scorecard ] || set -- env -u GITHUB_TOKEN -u GITHUB_AUTH_TOKEN -u GH_TOKEN "$@" # the DAST tools never see a GitHub token
  run_one "$pt" bash -c 'exec "$@" 2>/dev/null' _ "$@" || return 0
  scan_ok "$pt" ${PRC:-} || return 0
  [ "$pf" = "$ans" ] || grep -q '[^[:space:]]' "$pf" || { skip "$pt" "no report written"; return 0; }
  if pjson "$pk" "$pf" >"$tsv"; then
    ran+=" $pt"; while IFS=$'\t' read -r p l r m; do add "$pt" "$p" "$l" "$r" "$m"; done <"$tsv"
  else skip "$pt" "unparseable output"; fi
}
# pneed TOOL HINT: NOT CHECKED when the tool is not installed (returns 1).
pneed() { command -v "$1" >/dev/null && return 0; echo "NOT CHECKED: $1 (install: $2)" >&2; add "$1" "" 0 not-checked "install: $2"; missing+=" $1"; miss "$1" "install: $2"; return 1; }
if [ "${REVIEW_SCORECARD:-0}" = 1 ]; then
  sc_slug=$(git remote get-url origin 2>/dev/null | sed -E 's#^(https://([^/@]*@)?|ssh://git@|git@)github\.com[:/]##; s#\.git$##')
  case $sc_slug in */*) ;; *) sc_slug= ;; esac
  hubtool=scorecard
  if [ -z "${GITHUB_TOKEN:-}" ]; then skip scorecard "REVIEW_SCORECARD=1 needs GITHUB_TOKEN"
  elif [ -z "$sc_slug" ]; then skip scorecard "origin is not a github.com remote"
  elif pneed scorecard "brew install scorecard"; then
    GITHUB_AUTH_TOKEN=$GITHUB_TOKEN prun scorecard "$ans" scorecard scorecard --repo="github.com/$sc_slug" --format=json
  fi
fi
if [ -n "${REVIEW_DAST_URL:-}" ]; then
  hubtool=dast
  # Refuse anything with @, a backslash, whitespace or control characters; then only an exact localhost origin unless REVIEW_DAST_ALLOW_REMOTE=1 (which still needs http(s)://host).
  du=$REVIEW_DAST_URL dok=0
  case $du in *[[:space:][:cntrl:]\\@]*) ;; *) if [[ $du =~ ^https?://(localhost|127\.0\.0\.1|\[::1\])(:[0-9]+)?(/|$) ]] || { [ "${REVIEW_DAST_ALLOW_REMOTE:-0}" = 1 ] && [[ $du =~ ^https?://[][A-Za-z0-9.:-]+(/|$) ]]; }; then dok=1; fi ;; esac
  if [ "$dok" = 0 ]; then skip dast "REVIEW_DAST_URL refused: not an exact localhost http(s) origin (set REVIEW_DAST_ALLOW_REMOTE=1 only for a host you own and may scan)"
  elif ! curl -g --noproxy '*' -sf --max-time 5 -o /dev/null -- "$du" 2>/dev/null; then # an unreachable target would read as a clean scan; -g keeps [::1] literal, --noproxy: the probe never leaves through a proxy
    echo "NOT CHECKED: dast (target did not answer a curl probe, or curl is missing)" >&2; add dast "" 0 not-checked "target did not answer a curl probe, or curl is missing"
  else
    dr=$td/dast; mkdir -m 700 "$dr"
    # Conservative, not passive: nuclei sends real requests. Allowlist of info/low http templates tagged tech or exposure, minus risky tags; -ni = no interactsh (third-party OAST); -duc = no update check.
    nf=(-s info,low -type http -tags tech,exposure -etags default-login,xss,ssrf,oast,fuzz,fuzzing,takeover,cve,intrusive,dos,bruteforce,rce,sqli)
    if pneed nuclei "brew install nuclei"; then
      # template-count signal: an empty scan only means clean when templates actually matched the filters
      run_one nuclei bash -c 'exec "$@" 2>/dev/null' _ env -u GITHUB_TOKEN -u GITHUB_AUTH_TOKEN -u GH_TOKEN nuclei -tl -nc -duc "${nf[@]}" && scan_ok nuclei && {
        if [ "$(grep -c . "$out")" -gt 0 ]; then prun nuclei "$ans" nuclei nuclei -u "$du" -jsonl -silent -nc -ni -duc -rl 10 "${nf[@]}"
        else echo "NOT CHECKED: nuclei (no templates matched the filters; templates not installed?)" >&2; add nuclei "" 0 not-checked "no templates matched the filters (templates not installed?)"; fi
      } || true
    fi
    # zap-baseline.py: exit 0 pass, 1 fail, 2 warn (findings), 3 error. -m 1: one minute of spidering. docker only when no local script.
    # The docker run drops root (--user) onto the 700 report dir. ZAP may follow redirects: a redirect off the target is still requested.
    if command -v zap-baseline.py >/dev/null; then PRC="1 2" prun zap "$dr/zap.json" zap zap-baseline.py -t "$du" -J "$dr/zap.json" -m 1
    elif command -v docker >/dev/null; then PRC="1 2" prun zap "$dr/zap.json" zap docker run --rm --pull=never --user "$(id -u)" --network host -v "$dr:/zap/wrk:rw" ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t "$du" -J zap.json -m 1
    else pneed zap-baseline.py "pipx install zaproxy, or docker + ghcr.io/zaproxy/zaproxy:stable" || true; fi
  fi
fi
hubtool=

# guarddog: the npm packages a changed package-lock.json newly adds (name@version absent from the merge-base lock, so a version bump counts) that are already installed at the locked version
# (the installed package.json says so: a lock-only bump leaves the old code on disk, and scanning that would read as clean) get an offline YARA scan. It never installs and never runs `verify`;
# guarddog reads a non-directory argument as a registry package NAME and would fetch it, so only existing directories inside the repo are passed. 3.2.0 has no offline flag: its startup refresh of the
# typosquat top-package lists (github.com, hugovk.github.io, packages.ecosyste.ms) is stopped by pointing GUARDDOG_TOP_PACKAGES_CACHE_LOCATION at fresh stub lists, and the --no-sandbox retry (guarddog's
# own kernel sandbox is what otherwise blocks its network) adds a dead proxy. Only threat-* rules become leads (capability-* fire on benign code), and YARA rules are heuristics, so each lead says so.
# The install-hook rules (threat-npm-preinstall-script, threat-process-hooks) match the path */package.json, a nested one: a package's own root package.json, where install hooks live, is never flagged
# by them, so a newly added lock entry with hasInstallScript is a lead of its own (tool package-lock). Unleased: light.
# ponytail: package-lock.json only (no yarn.lock or pnpm-lock.yaml); add a parser when those repos need it.
# gdnew LOCK BASELOCK LEADS: "dir<TAB>name<TAB>version<TAB>flag" per package LOCK has and BASELOCK lacks, flag 1 = its lock entry has hasInstallScript (dir: the first copy inside the repo whose
# package.json version is the locked one, else "-"). LEADS gets finished rows: a package-lock lead per flagged package and a not-checked row per entry that cannot be scanned safely (no version, or control
# characters in its name, version or key). Every field is printable: a \r would split a row and the closing summary drops it silently, so control characters become "?". Non-zero when LOCK has no packages map.
gdnew() {
  python3 -I - "$@" <<'PY'
import json, os, sys
f, bf, lf = sys.argv[1:]
cl = lambda s: "".join(c if c.isprintable() else "?" for c in str(s)) or "?"
def pk(p):  # {lock key: (name, version, hasInstallScript)}; the root "", workspace roots and link entries are repo code, not a download
    d = json.load(open(p, encoding="utf-8"))["packages"]
    return {k: (str(v.get("name") or k.rsplit("node_modules/", 1)[1]), v.get("version"), v.get("hasInstallScript") is True) for k, v in d.items() if "node_modules/" in k and not v.get("link")}
try: old = {(n, v) for n, v, _ in pk(bf).values()}
except Exception: old = set()  # no usable lock at the merge-base: every package is new
new = {}
for k, (n, v, s) in pk(f).items():
    if (n, v) not in old: e = new.setdefault((n, v), [[], False]); e[0].append(k); e[1] = e[1] or s
def has(q, v):  # q holds version v: a lock-only bump leaves the old code installed, and scanning that would read as clean
    try: return json.load(open(os.path.join(q, "package.json"), encoding="utf-8")).get("version") == v
    except (OSError, ValueError, AttributeError): return False
root, d0, rows, leads = os.path.realpath(".") + os.sep, os.path.dirname(f), [], []
for (n, v), (ks, s) in sorted(new.items(), key=lambda kv: not kv[1][1]):  # stable: hasInstallScript packages first, so the cap and the time budget never leave them out
    nm, vs = cl(n), cl(v) if isinstance(v, str) else "?"
    ok = isinstance(v, str) and all(x.isprintable() for x in (n, v, f, *ks))
    if not ok: leads.append(("guarddog", cl(f), 0, "not-checked", f"{nm}@{vs}: the lock entry has no version, or control characters in its name, version or key; not scanned"))
    if s: leads.append(("package-lock", cl(f), 0, "has-install-script", f"{nm}@{vs} is newly added and its lock entry has hasInstallScript: it has a preinstall, install or postinstall script that npm runs on install. guarddog's install-hook rules never read a package's own root package.json, so read that script [heuristic]"))
    # the realpath test keeps a symlink or a .. key from leading a scan outside the repo
    p = next((q for q in (os.path.join(d0, k) for k in ks) if os.path.isdir(q) and (os.path.realpath(q) + os.sep).startswith(root) and has(q, v)), "-") if ok else "-"
    rows.append(f"{p}\t{nm}\t{vs}\t{int(s)}")
if leads: open(lf, "a", encoding="utf-8").write("".join("\t".join(map(str, r)) + "\n" for r in leads))
if rows: print("\n".join(rows))
PY
}
glk=$(changed '(^|/)package-lock\.json$')
if [ -n "$glk" ]; then
  hubtool=guarddog
  if [ "$full" = 1 ]; then skip guarddog "SKIPPED: --full has no base to find newly added packages against"
  else
    gdn=$td/gdnew gdb=$td/gdbase gdl=$td/gdleads; : >"$gdn"; : >"$gdl"
    gmb=$(git merge-base "$ref" HEAD 2>/dev/null || echo "$ref") # the lock as the diff above sees its base: the moved base tip would call the base's own bumps new
    while IFS= read -r f; do
      git show "$gmb:$f" >"$gdb" 2>/dev/null || echo '{}' >"$gdb" # no lock there: every package is new
      gdnew "$f" "$gdb" "$gdl" >>"$gdn" 2>/dev/null || skip guarddog "SKIPPED: $f has no packages map (lockfileVersion 1) or is unparseable"
    done <<<"$glk"
    cat "$gdl" >>"$raw" # the hasInstallScript leads and the named not-checked rows stand with or without guarddog
    gdT=$(grep -c . "$gdn" || true)
    if [ "$gdT" != 0 ] && { wiredx+=" guarddog"; have guarddog; }; then
      gdc=$td/gdcache gdP=0 gdS=0 gdR=0 gdN=0 gdQ=0 gdq= gdsb=() gdpx=() gdt0=$SECONDS gdbud=${REVIEW_GUARDDOG_BUDGET:-300} gdp=http://127.0.0.1:9
      case "$gdbud" in ''|*[!0-9]*) gdbud=300 ;; esac
      mkdir -p "$gdc"
      for gk in npm pypi rubygems go; do printf '{"downloaded_timestamp": %s, "packages": ["example"]}\n' "$(date +%s)" >"$gdc/top_${gk}_packages.json"; done
      gdrun() { run_one guarddog env GUARDDOG_TOP_PACKAGES_CACHE_LOCATION="$gdc" ${gdpx[@]+"${gdpx[@]}"} guarddog "$@" </dev/null; }
      gdscan() { gdrun npm scan ${gdsb[@]+"${gdsb[@]}"} --output-format json "$PWD/$1"; }
      gdok=0 # only a guarddog 3.x scans: the scan JSON was checked on 3.2.0, and any other answer is a named not-checked row, never a clean
      if gdrun --version; then
        if [ "$rc" = 0 ] && grep -qE '(^|[^0-9.])3\.[0-9]+\.[0-9]+' "$out"; then gdok=1
        else skip guarddog "SKIPPED: needs guarddog 3.x (the scan JSON was checked on 3.2.0); --version said: $(head -n1 "$out" | tr -d '[:cntrl:]' | cut -c1-60) (exit $rc)"; fi
      fi
      if [ "$gdok" = 1 ]; then
        while IFS=$'\t' read -r gp gnm gv _; do
          case "$gp" in ''|-) gdN=$((gdN + 1)); continue ;; esac
          gdP=$((gdP + 1))
          if [ "$gdP" -gt 25 ] || [ $((SECONDS - gdt0)) -ge "$gdbud" ]; then gdQ=$((gdQ + 1)); [ "$gdQ" -gt 10 ] || gdq+="${gdq:+, }$gnm@$gv"; continue; fi
          [ -d "$PWD/$gp" ] || { gdN=$((gdN + 1)); continue; } # a non-directory argument is a registry package NAME to guarddog: a fetch
          gdscan "$gp" || continue
          if [ "$rc" != 0 ] && [ "${#gdsb[@]}" = 0 ] && grep -qi 'sandbox initialization failed' "$out"; then # inside another sandbox its own kernel sandbox cannot start
            gdsb=(--no-sandbox) gdpx=(HTTP_PROXY=$gdp HTTPS_PROXY=$gdp ALL_PROXY=$gdp http_proxy=$gdp https_proxy=$gdp all_proxy=$gdp NO_PROXY= no_proxy=) # without it nothing blocks its network: a dead proxy does
            echo "review_checks: guarddog: kernel sandbox unavailable here (nested sandbox); scanning without it, network blocked by a dead proxy" >&2
            gdscan "$gp" || continue
          fi
          scan_ok guarddog || continue
          e=0; sjson guarddog "$ans" >"$tsv" || e=$?
          case "$e" in 0) gdS=$((gdS + 1)) ;; 3) gdR=$((gdR + 1)) ;; *) skip guarddog "unparseable output"; continue ;; esac # 3: a rule did not run (its own row says which); the hits of the others stay
          while IFS=$'\t' read -r gf gln grl gmsg; do
            if [ "$grl" = not-checked ]; then add guarddog "$gp" 0 not-checked "$gnm@$gv: $gmsg"; else add guarddog "$gp/$gf" "$gln" "$grl" "$gnm@$gv: $gmsg"; fi
          done <"$tsv"
        done < <(awk -F'\t' '$4 == 1' "$gdn"; awk -F'\t' '$4 != 1' "$gdn") # hasInstallScript packages first, across every lock
        if [ "$gdP" = 0 ]; then skip guarddog "SKIPPED: none of $gdT newly added packages is installed under node_modules at its locked version"
        elif [ "$gdS" = "$gdT" ]; then ran+=" guarddog"
        else
          [ $((gdS + gdR)) = 0 ] || ran+=" guarddog(scanned-$gdS-of-$gdT)"
          gdm="scanned $gdS of $gdT newly added packages in full; $gdN not installed at the locked version or unreadable"
          [ "$gdR" = 0 ] || gdm+="; $gdR scanned with a rule that did not run"
          [ "$gdQ" -le 10 ] || gdq+=" and $((gdQ - 10)) more"
          [ -z "$gdq" ] || gdm+="; over the cap of 25 or the ${gdbud}s time budget, not scanned: $gdq"
          add guarddog "" 0 not-checked "$gdm; a failed or partial scan has its own row"
        fi
      fi
    fi
  fi
  hubtool=
fi

# Optional, --full only: tenant_scope_check.py (Prisma id-only and unscoped list calls in server code); SKIPPED when the tree has no *.prisma.
if [ "$full" = 1 ]; then
  if [ -z "$(changed '\.prisma$')" ]; then skip tenant-scope "SKIPPED: no *.prisma"
  elif have python3 && run_one tenant-scope python3 -I "$here/tenant_scope_check.py" "$PWD" && scan_ok tenant-scope; then
    echo "tenant-scope: heuristic; scanned $(sed -nE 's/.*"server_files": ([0-9]+).*/\1/p' "$out" | tail -n1) server files$(sed -nE 's/.*"list_where_variable": ([1-9][0-9]*).*/, \1 list calls with a where built elsewhere were not judged/p' "$out" | tail -n1); silence is not proof of tenant isolation" >&2
    while IFS=$'\t' read -r p l r m; do add tenant-scope "$p" "$l" "$r" "$m"; done < <(sed -nE 's/^(.+):([0-9]+): (HIGH|MED|LEAD): ([^:]+): (.*)$/\1\t\2\t\4\t\5/p' "$out" | awk -F'\t' 'BEGIN{OFS=FS}{gsub(/ /,"-",$3)}1')
  fi
fi

# mtree REV DIR: write REV's committed files under DIR from raw blobs, so no filter, attribute or export-ignore of the reviewed repo changes what the
# map reads; symlinks, submodules and odd path parts are left out, and only file types the route map opens are written. A partial clone never fetches
# here: a blob that is not local, like any git or write failure, exits non-zero.
# ponytail: one cat-file call holds every written blob in memory; stream it if a source tree ever outgrows that.
mtree() { GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=none python3 -I - "$1" "$2" <<'PY'
import io, os, re, subprocess, sys
rev, dest = sys.argv[1:]
# Keep in step with the extensions and manifest names in route_auth_map.py.
READ = re.compile(rb"\.(ts|tsx|js|jsx|mjs|cjs|py|go|java|kt|php|rb|cs)$|(^|/)(nest-cli|package|tsconfig\.app)\.json$")
listing = subprocess.run(["git", "ls-tree", "-r", "-z", "--full-tree", rev], check=True, capture_output=True).stdout
want = []
for entry in listing.split(b"\0"):
    if not entry: continue
    meta, path = entry.split(b"\t", 1)
    mode, _, sha = meta.split()
    if mode in (b"100644", b"100755") and READ.search(path) and not any(x.lower() in (b"", b".", b"..", b".git") for x in path.split(b"/")): want.append((path, sha))
blobs = io.BytesIO(subprocess.run(["git", "cat-file", "--batch"], input=b"".join(sha + b"\n" for _, sha in want), check=True, capture_output=True).stdout)
for path, _ in want:
    reply = blobs.readline().split()
    if len(reply) != 3: sys.exit("a blob is not available locally")
    target = os.path.join(os.fsencode(dest), path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f: f.write(blobs.read(int(reply[2]) + 1)[:-1])
os.makedirs(dest, exist_ok=True)
PY
}
# mdelta MERGEBASE: print the map output in $td/headrows without the routes the merge-base already lists in $out; every other line passes through.
# A route is its file (a git rename followed), severity, method, path, whether it rests on a root hook and, where its line names one, the router object. Rows are counted per
# route: all of them are dropped only when HEAD has no more than the base. Line numbers and line text are never paired. A row that names no
# single route (UNJUDGED, several handlers in one row) is always kept.
# ponytail: a route removed and another with the same file, method, path and router object added in the same diff counts as the old one.
mdelta() { GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=none python3 -I - "$td/headrows" "$out" "$td/head" "$td/base" "$1" <<'PY'
import collections, os, re, subprocess, sys
head_out, base_out, head, base, mb = sys.argv[1:]
ROW = re.compile(r"^(.+):([0-9]+): (HIGH|MED): (\S+) (.*?) auth=(?=(root-hook;)?)\S+(?:; behind imported wrapper (\S+), .*|;.*)?$")
ROUTER = re.compile(r"(?<![\w$])([\w$]+)\s*\.\s*(?:get|post|put|patch|delete|all|route)\s*[<(]")
st = subprocess.run(["git", "diff", "--name-status", "-z", "-M", mb, "HEAD"], check=True, capture_output=True).stdout.decode("utf-8", "replace").split("\0")
renamed, i = {}, 0
while i < len(st) - 1:
    if st[i].startswith("R"): renamed[st[i + 1]] = st[i + 2]; i += 3
    else: i += 2
sources = {}
def router(root, path, n):
    f = os.path.join(root, path)
    if f not in sources:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh: sources[f] = fh.read().split("\n")
        except OSError: sources[f] = []
    found = ROUTER.search(sources[f][n - 1]) if 0 < n <= len(sources[f]) else None
    return found[1] if found else ""
def read(f):
    with open(f, encoding="utf-8", errors="replace") as fh: return fh.read().split("\n")
def routes(lines, root, names):
    for line in lines:
        m = ROW.match(line)
        yield line, m and (names.get(m[1], m[1]), m[3], m[4], m[5], m[6], m[7], router(root, m[1], int(m[2])))
old = collections.Counter(k for _, k in routes(read(base_out), base, renamed) if k)
here = list(routes(read(head_out), head, {}))
new = collections.Counter(k for _, k in here if k)
print("\n".join(line for line, k in here if not k or new[k] > old[k]))
PY
}
# mroutes: run the route map, output in $out. --full: over the work tree. Diff review: over HEAD's tree and, when that gives rows, over the
# merge-base tree too, keeping only the routes the base does not have. A crash or timeout of either run is a not-checked row, not a pass.
mroutes() {
  local s=$here/route_auth_map.py
  if [ "$full" = 1 ]; then run_one route-auth python3 -I "$s" "$PWD" && scan_ok route-auth; return; fi
  run_one route-auth python3 -I "$s" --each "$td/head" && scan_ok route-auth || return 1
  grep -qE ':[0-9]+: (HIGH|MED): ' "$out" || return 0
  cp "$out" "$td/headrows"
  mtree "$mb" "$td/base" || { skip route-auth "base tree not written"; return 1; }
  run_one route-auth python3 -I "$s" --each "$td/base" && scan_ok route-auth || return 1
  mdelta "$mb" >"$td/delta" || { skip route-auth "base comparison failed"; return 1; }
  cp "$td/delta" "$out"
}
# The route map also runs on a diff review that touches code (a deleted guard file counts): mdiff=1 once HEAD's tree is written.
mdiff=
if [ "$full" = 0 ] && git rev-parse --verify -q HEAD >/dev/null && command -v python3 >/dev/null &&
  git -c core.quotePath=false diff --name-only --no-renames "$base"...HEAD | grep -Ev "$XRE" | grep -E '\.(ts|tsx|js|jsx|mjs|cjs|py|go|java|kt|php|rb|cs)$' >/dev/null; then
  if mb=$(git merge-base "$base" HEAD) && mtree HEAD "$td/head"; then mdiff=1
  else skip route-auth "HEAD tree not written"; fi
fi

# route_auth_map.py: HIGH rows (a state-changing handler with no auth evidence) and MED leads become rows; INFO rows stay in the script's own report. SKIPPED when --full finds no handler. A diff review asks for one row per handler (--each), so a handler added to an old group is seen.
if { [ "$full" = 1 ] || [ -n "$mdiff" ]; } && have python3 && mroutes; then
  n=$(sed -nE 's/.*"handlers": ([0-9]+).*/\1/p' "$out" | tail -n1)
  u=$(sed -nE 's/.*"unjudged": ([0-9]+).*/\1/p' "$out" | tail -n1)
  if [ "$full" = 1 ] && [ "${n:-0}" = 0 ] && [ "${u:-0}" = 0 ]; then skip route-auth "SKIPPED: no HTTP handlers"
  else
    echo "route-auth: heuristic; scanned ${n:-0} handlers; silence is not proof of authentication" >&2
    while IFS=$'\t' read -r p l m; do add route-auth "$p" "$l" missing-auth "$m"; done < <(sed -nE 's/^(.+):([0-9]+): HIGH: (.*)$/\1\t\2\t\3/p' "$out")
    more=0
    while IFS=$'\t' read -r p l m; do
      if [ "$full" = 0 ] && [[ $m == *" route(s) accept "* ]] && ! grep -Fxq -- "$p" <<<"$all"; then more=$((more + 1)); continue; fi
      add route-auth "$p" "$l" not-checked "$m"
    done < <(sed -nE 's/^(.+):([0-9]+): UNJUDGED: (.*)$/\1\t\2\t\3/p' "$out")
    [ "$more" = 0 ] || add route-auth "" 0 not-checked "$more file(s) this diff does not touch hold routes in a language route-auth does not judge; --full lists them"
    while IFS=$'\t' read -r p l m; do add route-auth "$p" "$l" auth-unproven "lead: $m"; done < <(sed -nE 's/^(.+):([0-9]+): MED: (.*)$/\1\t\2\t\3/p' "$out")
  fi
fi

# Optional, --full only: the other maps.
if [ "$full" = 1 ]; then
  # ownership_sibling_check.py: each "path:line: OWNERSHIP: msg" line is a row (rule ownership-sibling); OWNERSHIP-CHECKED lines (the handler has its own check) stay in the script's output; a file it skipped is a not-checked row, never silent.
  if have python3 && run_one ownership python3 -I "$here/ownership_sibling_check.py" "$PWD" && scan_ok ownership; then
    echo "ownership: heuristic; silence is not proof of object-level authorization" >&2
    while IFS=$'\t' read -r p l m; do add ownership "$p" "$l" ownership-sibling "$m"; done < <(sed -nE 's/^(.+):([0-9]+): OWNERSHIP: (.*)$/\1\t\2\t\3/p' "$out")
    while IFS=$'\t' read -r p m; do add ownership "$p" 0 not-checked "not scanned: $m"; done < <(sed -nE 's/^ownership_sibling_check: skipped ([^:]+): (.*)$/\1\t\2/p' "$out")
  fi
  # route_auth_map.py --privileged: each "path:line: PRIV: msg" line (authentication but no role check on a privileged route) is a row (rule privileged-route).
  if have python3 && run_one privileged-route python3 -I "$here/route_auth_map.py" --privileged "$PWD" && scan_ok privileged-route; then
    echo "privileged-route: heuristic; silence is not proof of function-level authorization" >&2
    while IFS=$'\t' read -r p l m; do add privileged-route "$p" "$l" privileged-route "$m"; done < <(sed -nE 's/^(.+):([0-9]+): PRIV: (.*)$/\1\t\2\t\3/p' "$out")
    # the same run's "path:line: OWN: msg" lines (an authenticated NestJS write by client-sent id with no requester-to-owner check, API1) are tool ownership rows (rule missing-ownership-check); its "OWN-CHECKED: msg" lines are rows too (rule ownership-check-read, msg names the class and match read): check reading is a hint, never a reason to hide a route
    while IFS=$'\t' read -r p l m; do add ownership "$p" "$l" missing-ownership-check "$m"; done < <(sed -nE 's/^(.+):([0-9]+): OWN: (.*)$/\1\t\2\t\3/p' "$out")
    while IFS=$'\t' read -r p l m; do add ownership "$p" "$l" ownership-check-read "$m"; done < <(sed -nE 's/^(.+):([0-9]+): OWN-CHECKED: (.*)$/\1\t\2\t\3/p' "$out")
    # its "path:line: NOT-CHECKED: msg" lines (a file with a route-like decorator that gave no route, so its unparsed handlers were not judged) are not-checked rows, never silent
    while IFS=$'\t' read -r p l m; do add privileged-route "$p" "$l" not-checked "$m"; done < <(sed -nE 's/^(.+):([0-9]+): NOT-CHECKED: (.*)$/\1\t\2\t\3/p' "$out")
  fi
  # header_config.py: header-not-found and not-checked rows; header-found and header-middleware rows stay in the script's own output. SKIPPED when no supported web app is found.
  if have python3 && run_one header-config python3 -I "$here/header_config.py" "$PWD" && scan_ok header-config; then
    if grep -qx 'header-config: no supported web app found' "$out"; then skip header-config "SKIPPED: no supported web app"
    else
      grep -E '^header-config: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in header-not-found|not-checked) add header-config "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
  # attempt_limit_map.py: missing-attempt-limit rows (a password, one-time-code or reset-code check with no attempt-limit evidence); attempt-limit-evidence rows stay in the script's own output. SKIPPED when no credential check or sign-in route is found.
  if have python3 && run_one attempt-limit python3 -I "$here/attempt_limit_map.py" "$PWD" && scan_ok attempt-limit; then
    if grep -qx 'attempt-limit: no credential check or sign-in route found' "$out"; then skip attempt-limit "SKIPPED: no credential check or sign-in route"
    else
      grep -E '^attempt-limit: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in missing-attempt-limit) add attempt-limit "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
  # cost_limit_map.py: missing-cost-limit rows (a costly or unbounded endpoint with no rate or quota limit evidence); cost-limit-evidence rows stay in the script's own output. SKIPPED when no HTTP handler is found.
  if have python3 && run_one cost-limit python3 -I "$here/cost_limit_map.py" "$PWD" && scan_ok cost-limit; then
    if grep -qx 'cost-limit: no HTTP handler found' "$out"; then skip cost-limit "SKIPPED: no HTTP handler"
    else
      grep -E '^cost-limit: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in missing-cost-limit|unbounded-body) add cost-limit "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
  # insecure_defaults.py: rows for a security flag that defaults off, an auth check that fails open, TLS/JWT verification off, debug on by default, wildcard CORS with credentials. SKIPPED when no source file is found.
  if have python3 && run_one insecure-defaults python3 -I "$here/insecure_defaults.py" "$PWD" && scan_ok insecure-defaults; then
    if grep -qx 'insecure-defaults: no source files' "$out"; then skip insecure-defaults "SKIPPED: no source files"
    else
      grep -E '^insecure-defaults: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in *-*) [ -n "$l" ] && add insecure-defaults "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
  # http_timeout_map.py: http-no-timeout rows (a server-side fetch with no signal, or an axios/got call with no timeout, in any JS/TS server file). Leads. SKIPPED when it finds no JS/TS source.
  if have python3 && run_one http-timeout python3 -I "$here/http_timeout_map.py" "$PWD" && scan_ok http-timeout; then
    if grep -qx 'http-timeout: no source files' "$out"; then skip http-timeout "SKIPPED: no source files"
    else
      grep -E '^http-timeout: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in http-no-timeout) add http-timeout "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
  # redos_map.py: redos-backtracking and redos-polynomial rows (a regular expression in a JS/TS server file, measured slow in node under a time limit). Leads. SKIPPED when it finds no JS/TS source; patterns it did not measure are a not-checked row.
  if have python3 && run_one redos python3 -I "$here/redos_map.py" "$PWD" && scan_ok redos; then
    if grep -qx 'redos: no source files' "$out"; then skip redos "SKIPPED: no source files"
    else
      grep -E '^redos: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in redos-*|not-checked) add redos "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
  # migration_lock_map.py: sql-* rows (a plain index build, validating constraint, SET NOT NULL or column type change on a table an earlier migration created). Leads. Under --full, leads in migrations unchanged for 90 days become one count row. SKIPPED when it finds no migration SQL.
  if have python3 && run_one migration-lock python3 -I "$here/migration_lock_map.py" --collapse-old "$PWD" && scan_ok migration-lock; then
    if grep -qx 'migration-lock: no migration files' "$out"; then skip migration-lock "SKIPPED: no migration SQL"
    else
      grep -E '^migration-lock: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in sql-*|not-checked) add migration-lock "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
  # sql_policy_map.py: open-write-policy, anon-insert-policy and definer-dynamic-sql rows (leads) from every .sql file. SKIPPED when there is none; a crash or an unread file is a not-checked row.
  if have python3 && run_one sql-policy python3 -I "$here/sql_policy_map.py" "$PWD" && scan_ok sql-policy; then
    if grep -qx 'sql-policy: no SQL files' "$out"; then skip sql-policy "SKIPPED: no SQL files"
    else
      grep -E '^sql-policy: ' "$out" >&2 || true
      while IFS=$'\t' read -r p l r m; do add sql-policy "$p" "$l" "$r" "lead: $m"; done < <(sed -nE 's/^(.+):([0-9]+): (HIGH|MED): ([a-z-]+): (.*)$/\1\t\2\t\4\t\5/p' "$out")
      while IFS=$'\t' read -r p l m; do add sql-policy "$p" "$l" not-checked "$m"; done < <(sed -nE 's/^(.+):([0-9]+): NOT-CHECKED: (.*)$/\1\t\2\t\3/p' "$out")
    fi
  fi
  # csrf_cookie_map.py: missing-csrf-protection rows (a cookie-session POST/PUT/PATCH/DELETE handler with no anti-forgery token, Origin check or CSRF layer) missing-cookie-flags rows (a session cookie set without Secure, HttpOnly or SameSite) and one csrf-samesite-only row (LOW: handlers cleared only by a SameSite cookie). SKIPPED when it finds no handler or cookie.
  if have python3 && run_one csrf-cookie python3 -I "$here/csrf_cookie_map.py" "$PWD" && scan_ok csrf-cookie; then
    if grep -qx 'csrf-cookie: no HTTP handler or cookie found' "$out"; then skip csrf-cookie "SKIPPED: no HTTP handler or cookie"
    else
      grep -E '^csrf-cookie: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in missing-csrf-protection|missing-cookie-flags|csrf-samesite-only) add csrf-cookie "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
  # pii_data_map.py: plaintext-national-id (SSN-shaped literal or national-id key with a quoted digit string), unencrypted-national-id-column (Python model attribute) and raw-pii-to-third-party (raw email or phone sent to an analytics host) rows; values are never printed. SKIPPED when it finds no source file.
  if have python3 && run_one pii-data python3 -I "$here/pii_data_map.py" "$PWD" && scan_ok pii-data; then
    if grep -qx 'pii-data: no source file found' "$out"; then skip pii-data "SKIPPED: no source file"
    else
      grep -E '^pii-data: ' "$out" >&2 || true
      while IFS=$'\t' read -r f l r m; do case "$r" in plaintext-national-id|unencrypted-national-id-column|raw-pii-to-third-party) add pii-data "$f" "$l" "$r" "$m" ;; esac; done <"$out"
    fi
  fi
fi

lease_drop

# Built-in, no tool to install: NUL/C0 control and hidden/bidi characters in the changed text files (invisible_chars.py, the code
# scripts/audit_skills.py also uses). Cheap, so unleased. Rows: tool invisible-chars, rule control-char|hidden-unicode|not-checked, message has the codepoint and col.
ic="$here/invisible_chars.py"; cf=$(changed '.' | grep -Ev '(^|/)(third_party|Pods|bower_components)/|\.min\.js$' || true)
if [ -n "$cf" ]; then
  if [ ! -f "$ic" ]; then skip invisible-chars "invisible_chars.py missing"  # skip adds the not-checked row
  else
    icok=0; run_one invisible-chars python3 "$ic" <<<"$cf" && scan_ok invisible-chars && icok=1
    # rows are flushed per row, so a timeout still yields the findings made so far (a crash leaves a traceback in $out, not rows); the timeout/crash not-checked row comes from skip
    if [ "$icok" = 1 ] || [ "$rc" = 124 ] || [ "$rc" = 142 ]; then while IFS=$'\t' read -r f l r m; do [ -z "$m" ] || add invisible-chars "$f" "$l" "$r" "$m"; done <"$out"; fi
  fi
fi

# Built-in, no tool to install: one-line leads over the changed files (line_leads.py). Rows: tool line-leads, rule stripped-identity|token-in-web-storage|plain-http-send|keyed-redirect|mailto-unencoded|in-allow-list|dead-host|not-checked.
ll="$here/line_leads.py"
if [ -n "$cf" ]; then
  if [ ! -f "$ll" ]; then skip line-leads "line_leads.py missing"
  else
    lla=(); [ "${REVIEW_DEAD_HOSTS:-0}" != 1 ] || lla=(--hosts)
    llok=0; run_one line-leads python3 -I "$ll" ${lla[@]+"${lla[@]}"} <<<"$cf" && scan_ok line-leads && llok=1
    if [ "$llok" = 1 ] || [ "$rc" = 124 ] || [ "$rc" = 142 ]; then while IFS=$'\t' read -r f l r m; do [ -z "$m" ] || add line-leads "$f" "$l" "$r" "$m"; done <"$out"; fi
  fi
fi

# Built-in, no tool to install: AI agents that text written by others can steer, in changed workflows and agent start files
# (agent_workflow_injection.py; every tracked file under --full). Rows: tool agent-injection, rule agent-untrusted-input|agent-head-checkout|agent-broad-tools|
# agent-file-untrusted-input|agent-file-no-tool-list|not-checked. Cheap, so unleased. Leads, not findings; zizmor still owns generic script injection.
ai="$here/agent_workflow_injection.py"
wf=$(changed '^\.github/workflows/[^/]+\.ya?ml$|(^|/)(commands|agents|routines)/.*\.md$|(^|/)(crontab[^/]*|cron\.d/[^/]+|Makefile|makefile|GNUmakefile|package\.json)$|\.(cron|crontab|plist|timer|service|ya?ml|mk|sh|bash|zsh|py|js|cjs|mjs|jsx|ts|cts|mts|tsx)$|(^|/)(bin|scripts)/[^/.]+$')
# only agent files and files with an agent start go on; if the filter itself fails, all of them do
if [ -n "$wf" ] && [ -f "$ai" ] && rel=$(tlim python3 -I "$ai" --relevant <<<"$wf" 2>/dev/null); then wf=$rel; fi
if [ -n "$wf" ]; then
  if [ ! -f "$ai" ]; then skip agent-injection "agent_workflow_injection.py missing"
  else
    aiok=0; run_one agent-injection python3 -I "$ai" <<<"$wf" && scan_ok agent-injection && aiok=1
    if [ "$aiok" = 1 ] || [ "$rc" = 124 ] || [ "$rc" = 142 ]; then while IFS=$'\t' read -r f l r m; do [ -z "$m" ] || add agent-injection "$f" "$l" "$r" "$m"; done <"$out"; fi
  fi
fi

# Built-in, no tool to install: risky agent and MCP config in changed .mcp.json, .cursor/mcp.json, .vscode/mcp.json, .claude/settings*.json (mcp_config_check.py). Rows: tool mcp-config, rules mcp-unpinned|mcp-insecure-url|mcp-literal-secret|agent-broad-allow|hook-pipe-shell|mcp-auto-approve|mcp-preapproved|not-checked. Cheap, so unleased; leads.
mc=$(changed '(^|/)(\.mcp\.json|\.cursor/mcp\.json|\.vscode/mcp\.json|\.claude/settings[^/]*\.json)$')
if [ -n "$mc" ]; then
  if [ ! -f "$here/mcp_config_check.py" ]; then skip mcp-config "mcp_config_check.py missing"
  else
    mcok=0; run_one mcp-config python3 -I "$here/mcp_config_check.py" <<<"$mc" && scan_ok mcp-config && mcok=1
    if [ "$mcok" = 1 ] || [ "$rc" = 124 ] || [ "$rc" = 142 ]; then while IFS=$'\t' read -r f l r m; do [ -z "$m" ] || add mcp-config "$f" "$l" "$r" "$m"; done <"$out"; fi
  fi
fi

# Built-in, no tool to install: distinct non-reserved email addresses per changed file, binary data files included (committed_personal_data.py), over the same $cf as invisible-chars (vendored paths skipped). Cheap, so
# unleased: it reads each file's bytes once (capped at 32 MiB). Rows: tool committed-data, rule email-addresses|not-checked (the row with path `.` is the repository total over files below the file threshold); the message has counts or the container format, never a value. No likely-fixture hint or tag (a real address in a fixture is still a leak); only the message leads `likely fixture:`, from the path and the share of placeholder-style or reserved-domain addresses.
pd="$here/committed_personal_data.py"
if [ -n "$cf" ]; then
  if [ ! -f "$pd" ]; then skip committed-data "committed_personal_data.py missing"
  else
    pdok=0; run_one committed-data python3 "$pd" --stdin <<<"$cf" && scan_ok committed-data && pdok=1
    # flushed per row, as above: a timeout still yields the findings made so far
    if [ "$pdok" = 1 ] || [ "$rc" = 124 ] || [ "$rc" = 142 ]; then while IFS=$'\t' read -r f l r m; do add committed-data "$f" "$l" "$r" "$m"; done <"$out"; fi
  fi
fi

# Built-in, no tool to install: dependency currency (dependency_currency.py). Reads each changed manifest, lockfile (direct + transitive), Dockerfile, workflow and runtime pin (vendored dirs are flagged), asks the ecosystem registries for the newest stable release,
# OSV for known vulnerabilities and CISA KEV for exploited ones, and endoflife.date for end-of-life runtimes. Rows: tool dep-currency, rule kev|vulnerable|eol|outdated|drift|unpinned|vendored|not-checked (KEV first); a lookup that fails is a not-checked row (NOT RUN), never "up to date". Needs network; unleased.
dc="$here/dependency_currency.py"
dcf=$(printf '%s\n' "$all" | grep -E '(^|/)(package(-lock)?\.json|npm-shrinkwrap\.json|uv\.lock|setup\.py|\.tool-versions|\.?mise\.toml|\.php-version|vendor/composer/installed\.json|buildSrc/.*\.kt|yarn\.lock|[^/]*(requirements|constraints?)[^/]*\.(txt|in)|(requirements?|reqs?)/[^/]+\.(txt|in)|poetry\.lock|Pipfile(\.lock)?|setup\.cfg|rust-toolchain(\.toml)?|gradle\.properties|gradle-wrapper\.properties|go\.mod|pom\.xml|[^/]*\.gradle(\.kts)?|gradle\.lockfile|lockfile\.json|[^/]*\.versions\.toml|Cargo\.(toml|lock)|composer\.(json|lock)|Dockerfile[^/]*|[^/]*\.Dockerfile|\.nvmrc|\.node-version|\.python-version|runtime\.txt|\.ruby-version|pnpm-lock\.yaml|pyproject\.toml|(docker-)?compose[^/]*\.ya?ml|action\.ya?ml|\.github/(workflows|actions)/.*\.ya?ml|PKG-INFO)$' || true)  # PKG-INFO: a vendored Python package has no package.json-style manifest, only this
dcy=$(printf '%s\n' "$all" | grep -E '\.ya?ml$' | tr '\n' '\0' | xargs -0 grep -lsE -m1 -- '^apiVersion:' || true)  # Kubernetes manifests: container images
[ -n "$dcy" ] && dcf=$(printf '%s\n%s\n' "$dcf" "$dcy" | sed '/^$/d' | sort -u)
if [ -n "$dcf" ]; then
  if [ "${REVIEW_OFFLINE:-}" = 1 ]; then add dep-currency "" 0 not-checked "offline: REVIEW_OFFLINE=1, registry, OSV, KEV and endoflife.date lookups skipped"
  elif [ ! -f "$dc" ]; then skip dep-currency "dependency_currency.py missing"
  else
    dcok=0; run_one dep-currency python3 "$dc" --stdin --budget "$((tmo * 3 / 4))" $([ "$wr" = 1 ] && echo --full) <<<"$dcf" && scan_ok dep-currency && dcok=1
    if [ "$dcok" = 1 ] || [ "$rc" = 124 ] || [ "$rc" = 142 ]; then while IFS=$'\t' read -r f l r m; do [ -z "$m" ] || add dep-currency "$f" "$l" "$r" "$m"; done <"$out"; fi
  fi
fi

# Built-in, no tool to install: dependency risk (dep_risk.py), offline. New or changed deps in a changed package.json, requirements*.txt, pyproject.toml or setup.py: typosquat-near names, git/URL specs, floating
# specs, install scripts. Rows: tool dep-risk; leads for the reviewer, never verdicts. Registry age and maintainer signals are not offline-derivable, so they are not checked here (dep-currency and guarddog cover them online).
dr="$here/dep_risk.py"
drf=$(changed '(^|/)(package\.json|[^/]*requirements[^/]*\.txt|pyproject\.toml|setup\.py)$')
if [ -n "$drf" ]; then
  if [ ! -f "$dr" ]; then skip dep-risk "dep_risk.py missing"
  else
    wired+=" dep-risk"; if [ "$full" = 1 ]; then drb=$base; else drb=$(git merge-base "$ref" HEAD 2>/dev/null || echo "$ref"); fi
    if run_one dep-risk bash -c 'python3 -I "$1" --base "$2" <<<"$3"' _ "$dr" "$drb" "$drf" && scan_ok dep-risk; then
      while IFS=$'\t' read -r f l r m; do [ -z "$m" ] || add dep-risk "$f" "$l" "$r" "$m"; done <"$out"
    fi
  fi
fi

# CodeQL (route-only, never bundled; opt-in with REVIEW_CODEQL=1 because its license allows OSI-licensed code only): Python and JavaScript/TypeScript need no build. One database per language over the whole repo, analyzed with the language's default queries and --no-download
# (a cold query-pack cache is a "not run", never clean); in diff mode only rows on changed files are kept. Not installed: NOT CHECKED, only when a changed file matches. Heavy, so it takes the lease.
# REVIEW_CODEQL_QUERIES adds query specs (see below). Flags verified against the CodeQL CLI manual (database create / analyze) on 2026-11-12; --format=sarifv2.1.0, not sarif-latest (whose version drifts per release).
for cqp in 'python;\.py$' 'javascript-typescript;\.(js|jsx|mjs|cjs|ts|tsx)$'; do
  cql=${cqp%%;*}; cqf=$(changed "${cqp#*;}"); [ -n "$cqf" ] || continue
  hubtool=codeql
  if [ "${REVIEW_CODEQL:-}" != 1 ]; then echo "NOT CHECKED: codeql (off by default (license: OSI-licensed code only); set REVIEW_CODEQL=1)" >&2; add codeql "" 0 not-checked "off by default (license: OSI-licensed code only); set REVIEW_CODEQL=1"; hubtool=; break; fi
  if ! command -v codeql >/dev/null; then echo "NOT CHECKED: codeql (install: brew install codeql)" >&2; add codeql "" 0 not-checked "install: brew install codeql"; missing+=" codeql"; miss codeql "install: brew install codeql"; hubtool=; break; fi
  lease_take || { skip codeql "heavy lease full"; hubtool=; break; }
  case " $wired " in *" codeql "*) ;; *) wired+=" codeql" ;; esac # counted only when installed: a missing tool is NOT CHECKED above, so it never skews the ran/wired ratio of repos that do not use it
  cdb=$td/cql-$cql
  if run_one codeql codeql database create "$cdb" --language="$cql" --source-root=. --overwrite --threads=1 && scan_ok codeql; then
    : >"$rep"
    # REVIEW_CODEQL_QUERIES: query packs and suites run on top of the language's default pack ({lang}: python or javascript). A spec naming a path
    # of the reviewed repository is never passed (that repository must not pick the queries); if they fail, the default queries still run.
    cqa=(); IFS=$' \t\n' read -r -d '' -a cqw <<<"${REVIEW_CODEQL_QUERIES:-}" || true
    if [ ${#cqw[@]} -gt 0 ]; then
      for q in "codeql/{lang}-queries" "${cqw[@]}"; do
        q=${q//\{lang\}/${cql%%-*}}
        if [[ $q != /* && -e ${q%%:*} ]]; then cqa=(); add codeql "" 0 not-checked "REVIEW_CODEQL_QUERIES not used: $q is a path inside the reviewed repository; default queries only"; break; fi
        cqa+=("$q")
      done
    fi
    if run_one codeql codeql database analyze "$cdb" ${cqa[@]+"${cqa[@]}"} --format=sarifv2.1.0 --output="$rep" --no-download --threads=1 && {
      [ "$rc" = 0 ] || [ ${#cqa[@]} = 0 ] || {
        add codeql "" 0 not-checked "REVIEW_CODEQL_QUERIES did not run for $cql (exit $rc); default queries only (fetch a missing pack once: codeql pack download NAME)"
        nr+="${nr:+, }codeql extra queries ($cql)"; : >"$rep"
        run_one codeql codeql database analyze "$cdb" --format=sarifv2.1.0 --output="$rep" --no-download --threads=1; }; } && scan_ok codeql; then
      if sjson codeql "$rep" >"$tsv"; then
        case " $ran " in *" codeql "*) ;; *) ran+=" codeql" ;; esac
        while IFS=$'\t' read -r f l r m; do [ "$full" = 1 ] || grep -qxF -- "$f" "$td/files" || continue; add codeql "$f" "$l" "$r" "$m"; done <"$tsv"
      else skip codeql "unparseable output"; fi
    fi
  fi
  hubtool=
done

# Built-in, no tool to install, base mode only: unchanged call sites of a function whose call arguments this diff changed (sibling_sweep.py; read-only git diff and git grep against commits, no checkout).
# Cheap, so unleased. Rows: tool sibling-sweep, rule unchanged-sibling-call|not-checked; leads for the reviewer to open, never findings. The script's one-line stderr summary lands in $out too and is not a row (no tabs).
ss="$here/sibling_sweep.py"
if [ "$full" != 1 ] && [ -n "$files" ]; then
  if [ ! -f "$ss" ]; then skip sibling-sweep "sibling_sweep.py missing"
  else
    if run_one sibling-sweep python3 -I "$ss" --repo . --base "$base" && scan_ok sibling-sweep; then  # rows are written once at the end, so a timeout or crash leaves none
      while IFS=$'\t' read -r f l r m; do [ -z "$m" ] || add sibling-sweep "$f" "$l" "$r" "$m"; done <"$out"  # the stderr summary line has no tabs: not a row
    fi
  fi
fi

# Opt-in only (--fuzz or REVIEW_FUZZ=1, never because of --full or --full-history: it executes repo test code, like --tests): each Go native fuzz target (func FuzzXxx(*testing.F)) for min(10, remaining-5)s,
# at most REVIEW_FUZZ_MAX (default 5) targets and at most --timeout seconds in total, in its own process group (no orphaned fuzz.test worker). Tool fuzz, rule go-fuzz-crash: one row per crasher naming its
# testdata/fuzz corpus path; the crasher file is deleted after the row when untracked and a plain testdata/fuzz/<Name>/<hex> path (the audited tree is left as found), its input is quoted in the message. Needs go >= 1.20 (go -C).
if [ "$fuzz" = 1 ] || [ "${REVIEW_FUZZ:-}" = 1 ]; then
  fz=$(git grep -nE '^func Fuzz[A-Za-z0-9_]*\([A-Za-z_]+ \*testing\.F\)' -- '*_test.go' 2>/dev/null | grep -Ev "$XRE" || true)
  gv=$(env GOTOOLCHAIN=local GOPROXY=off go env GOVERSION 2>/dev/null || true); gv=${gv#go}
  if [ -z "$fz" ]; then :
  elif ! command -v go >/dev/null; then skip fuzz "go missing (install: brew install go)"
  elif case $gv in ''|0.*|1.[0-9]|1.[0-9].*|1.1[0-9]|1.1[0-9].*) true ;; *) false ;; esac; then skip fuzz "go ${gv:-version unknown} is too old; needs >= 1.20 for go -C"
  else
    fzn=0 fzt=$SECONDS tmo0=$tmo
    while IFS=: read -r f l s; do
      [ $((fzn += 1)) -le "${REVIEW_FUZZ_MAX:-5}" ] || { skip fuzz "over REVIEW_FUZZ_MAX; $f:$l not run"; continue; }
      fzr=$((tmo0 - (SECONDS - fzt))); [ "$fzr" -ge 7 ] || { skip fuzz "total fuzz time (--timeout ${tmo0}s) spent; $f:$l not run"; continue; }
      n=${s#func }; n=${n%%(*}; d=$(dirname "$f"); ft=$((fzr - 5)); [ "$ft" -le 10 ] || ft=10
      tmo=$((fzr + 3)) # outer timebox sits just above the perl group-killer
      run_one fuzz perl -e 'setpgrp(0,0); my $t=shift; my $p=fork; exec @ARGV or exit 127 unless $p; $SIG{ALRM}=sub{$SIG{TERM}="IGNORE"; kill "TERM",-$$; exit 124}; $SIG{$_}=sub{$SIG{TERM}="IGNORE"; kill "TERM",-$$; for(1..20){last if waitpid($p,1); select undef,undef,undef,0.1} kill "KILL",-$$} for qw(TERM INT HUP); alarm $t; waitpid($p,0); exit($?>>8)' "$fzr" \
        env GOPROXY=off GOTOOLCHAIN=local go -C "$d" test -mod=readonly -run='^$' -fuzz="^$n\$" -fuzztime="${ft}s" . </dev/null || { tmo=$tmo0; continue; }
      tmo=$tmo0
      [ "$rc" = 0 ] || { c=$(sed -n 's/.*Failing input written to //p' "$out" | head -n1)
        # c comes from repo-controlled go output: only a plain corpus path is trusted, and only an untracked file is deleted
        if printf '%s\n' "$c" | grep -qE '^testdata/fuzz/[A-Za-z0-9_]+/[0-9a-f]+$'; then cf=$d/$c; cf=${cf#./}; iv=$(sed -n 2p "$cf" 2>/dev/null | cut -c1-80)
          add fuzz "$cf" 0 go-fuzz-crash "$n crashed on $iv; corpus file $cf (deleted after this run if untracked; re-run: go -C $d test -run=^\$ -fuzz=^$n\$ to regenerate it)"
          if ! git ls-files --error-unmatch -- "$cf" >/dev/null 2>&1; then rm -f -- "$cf"; rmdir -- "$(dirname "$cf")" "$d/testdata/fuzz" "$d/testdata" 2>/dev/null || true; fi
        else skip fuzz "$n exit $rc"; fi; }
    done <<<"$fz"
  fi
fi
# Inventory only (--full, runs nothing): atheris, cargo-fuzz and jazzer targets, rule fuzz-target-inventory (detected, not run).
if [ "$full" = 1 ]; then
  { { git grep -lE '^[[:space:]]*(import|from) atheris' -- '*.py' || true; } | sed 's/$/\tatheris/'; { git ls-files | grep -E '(^|/)fuzz/fuzz_targets/[^/]+\.rs$' || true; } | sed 's/$/\tcargo-fuzz/'
    { git grep -lE 'fuzzerTestOneInput|@FuzzTest' -- '*.java' '*.kt' || true; } | sed 's/$/\tjazzer/'; } 2>/dev/null | { grep -Ev "$XRE" || true; } | while IFS=$'\t' read -r f k; do add fuzz "$f" 0 fuzz-target-inventory "$k target (detected, not run)"; done
fi

if [ "$tests" = 1 ]; then
  if [ -z "${REVIEW_TEST_CMD:-}" ]; then skip tests "REVIEW_TEST_CMD not set"
  elif run_one tests bash -c "$REVIEW_TEST_CMD"; then
    [ "$rc" = 0 ] || add tests "" 0 test-failed "REVIEW_TEST_CMD exited $rc: $(tail -n1 "$out")"
  fi
fi

# report: everything from here to the end of the file also runs from cut_short.
trap '' HUP INT TERM; rp=1 # all scanners are done: a signal must not print the report twice
# A scanner's own settings file in this scan can switch findings off: one not-checked row per file, for scanners with work here.
smsg="this change adds or edits the scanner's own settings; what they switch off is not in these results: read the file"
usmsg="this change adds or edits the settings of a scanner that did not run here; they can switch off its later findings: read the file" # a diff review only: the scanner of the changed file did not run
[ "$wr" = 0 ] || smsg="the project's own settings for this scanner; what they switch off is not in these results"
mb=; [ "$wr" = 1 ] || mb=$(git merge-base "$base" HEAD) || mb=
# ruff_part FILE: a pyproject.toml has ruff settings, and a diff review names it only when the change touches them (Python before 3.11 cannot read TOML: by text)
ruff_part() { python3 -I -c 'import subprocess, sys
new = open(sys.argv[1], encoding="utf-8", errors="replace").read()
try: import tomllib
except ImportError: sys.exit(0 if "[tool.ruff" in new else 3)
def part(t):
    try: return tomllib.loads(t).get("tool", {}).get("ruff")
    except ValueError: return t
old = subprocess.run(["git", "show", sys.argv[2] + ":./" + sys.argv[1]], capture_output=True).stdout.decode("utf-8", "replace") if sys.argv[2] else ""
sys.exit(3 if part(new) in (None, part(old)) else 0)' "$1" "$mb" || [ $? != 3 ]; } # a crash names the file
if [ -f "$here/scanner_settings.tsv" ]; then
  # most scans hold no such file: one question to git for the whole list, the rows one by one only when it names a file
  cfg=$(set -f; grep -Fxf <(git -c core.quotePath=false --icase-pathspecs ls-files -- $(grep -v '^#' "$here/scanner_settings.tsv" | cut -f2)) <<<"$files" || true)
  [ -z "$cfg" ] || while IFS=$'\t' read -r sct spec need; do
    case " $ran " in *" $sct "*|*" $sct("*) msg=$smsg ;; *) # a diff review names a changed file also when its scanner did not run
      [ "$wr" = 0 ] && [ "$sct" != - ] || continue
      # ansible-lint, checkov and tflint: a row of its own already says that its settings kept it from running
      ! grep -qE "^$sct"$'\t.*(its config is code|set REVIEW_TEST_CMD)' "$raw" || continue
      msg=$usmsg ;;
    esac
    [ "$sct" != tflint ] || [ "$msg" = "$usmsg" ] || [ -n "${REVIEW_TEST_CMD:-}" ] || continue # without it, tflint already names the folder it leaves out
    while IFS= read -r f; do
      if [ -f "$f" ] && { [ -z "$need" ] || grep -qF -- "$need" "$f"; } && { [ "$need" != ruff ] || ruff_part "$f"; }; then add "$sct" "$f" 0 not-checked "$msg"; fi
    done < <(grep -Fxf <(git -c core.quotePath=false --icase-pathspecs ls-files -- "$spec") <<<"$files" || true) # the short list is the pattern: 40,000 patterns a row take half a minute; any letter case: some disks ignore it
  done <"$here/scanner_settings.tsv"
else add review-scope "" 0 not-checked "scanner_settings.tsv is missing: scanner settings files were not named"; fi
r=; for t in $ran; do case " $failed " in *" ${t%%(*} "*) ;; *) r+=" $t" ;; esac; done; ran=$r
# --only: a name that no check has (a typing mistake) must not read as a clean scan; such a run is not recorded either, the last whole scan stays on record
# Hygiene too: an assert in a test file (B101, S101) is how a test checks, and unsorted imports (I001) are style. Other rows of the same file stay.
if [ "$hyg" = 0 ] && [ -s "$raw" ]; then
  LC_ALL=C awk -F'\t' -v n="$td/hyg" '
    ($1=="ruff" && $4=="I001") || (($1=="bandit" && $4=="B101") || ($1=="ruff-security" && $4=="S101")) && $2 ~ /(^|\/)(tests?|__tests__)\/|(^|\/)(test_[^\/]*|[^\/]*_test|conftest)\.py$/ {h++; next}
    {print}
    END {if (h) print h >>n}' "$raw" >"$td/raw.kept" && cat "$td/raw.kept" >"$raw"
fi
[ -z "$only" ] || case " $ran $nr $( { cut -d' ' -f2 "$td/progress"; cut -f1 "$raw"; } 2>/dev/null | sort -u | tr '\n' ' ')" in *" $only "*|*" $only("*|*" $only-history "*) ;; *) w="no check of that name ran (a mistyped name, see --list-tools, or no file here that it reads)"; p=$only; case $only in go-vet) p=go ;; node-check) p=node ;; ruff) command -v ruff >/dev/null || missing+=" ruff" ;; esac; case " $missing " in *" $p "*) w="$p is not installed" ;; esac; add review-scope "" 0 not-checked "--only $only: $w, so this run says nothing about it" ;; esac
# "new" flags, diff mode only (a --full or --history row may sit on a line no diff added). Flags are pinned so user git config cannot change the parse:
# --inter-hunk-context=0 and --no-color keep hunk counts and headers exact, the prefixes fix the "+++ b/" name, and -a gives a text file with a NUL byte (invisible-chars rows) hunks instead of "Binary files differ".
# Most rows read the working tree but the diff reads commits (sibling-sweep reads HEAD, so for it null is only cautious), so a row in a file whose working copy differs from HEAD (edited, staged or not, or untracked) is flagged null, not a guessed true/false: $td/dirty is `git status --porcelain -z` (an "XY path" entry per file; --no-renames lists both sides of a rename, -uall every untracked file). --no-optional-locks keeps it a pure read: `git diff HEAD` rewrote .git/index for a file that only changed its mtime even with that flag (git 2.50.1). If a git read here fails, "new" is omitted from every row and stderr says so.
# ponytail: ignored untracked files and assume-unchanged/skip-worktree edits are not listed (add --ignored if a row ever needs the first); a file staged different from HEAD but reverted in the working tree is listed too, where null is only cautious.
ud=; if [ "$wr" = 0 ]; then ud=$td/udiff; { git -c core.quotePath=false diff -U0 --inter-hunk-context=0 -M -a --no-color --no-ext-diff --no-textconv --src-prefix=a/ --dst-prefix=b/ "$base"...HEAD >"$ud" && git --no-optional-locks status --porcelain -z --no-renames -uall >"$td/dirty"; } || { ud=; echo 'review_checks: could not list files that differ from HEAD; "new" omitted' >&2; }; fi
[ -z "$ld" ] || exec >"$ld/leads.json" # --short: the rows go to the file, the summary to the screen
REVIEW_OWN="$td/own" REVIEW_ALL="$td/all" REVIEW_XRE="$XRE" REVIEW_WR="$wr" REVIEW_HIST="$hist" REVIEW_STATE="${cut:+/dev/null/}${only:+/dev/null/}$(git rev-parse --git-common-dir)/review-checks-last.json" HERE="$here" python3 -I - "$raw" "$ran" "$missing" "$nex" "$dg" "$w1" "$nice19" "$wired" "$gap" "$wiredx" "$ud" "$td/dirty" <<'PY'
import functools, json, os, re, shlex, sys, time
from collections import Counter
rows = [l.rstrip("\n").split("\t") for l in open(sys.argv[1], encoding="utf-8", errors="replace")]
own = set(open(os.environ["REVIEW_OWN"], encoding="utf-8", errors="replace").read().split("\n")) - {""}
if own:  # kept: a history row (about old content), and in a diff review, which also reads the commits, a row about a file whose committed version differs from its working copy
    differs = {e[3:] for e in open(sys.argv[12], "rb").read().decode("utf-8", "replace").split("\0") if e[:2] != "??"} if sys.argv[11] else set() if os.environ.get("REVIEW_WR") == "1" else own  # no list in a diff review: every row stays
    gone = own - differs
    rows = [t for t in rows if t[0] in ("gitleaks-history", "secret-exposure") or len(t) < 2 or not t[1] or os.path.relpath(t[1]) not in gone]
    rows.append(["own-files", "", "0", "not-checked", f"{len(own)} file(s) in the working tree, ignored ones included, left out: byte-identical to the same file of the running Perun copy; a changed or added file beside them is still checked"])
# review-scope: one row for what was left out, so that "no findings" is not taken for "looked at and clean". It is absent when only files without code were left
# out (pictures, fonts, texts, lock, map and keep files, empty files, links): a row that always stands is not read any more. audit_sweep.py ENV matches its first words.
# Kinds: the secret rules read them, one p/default rule looks for v-html in .vue and sibling-sweep for call sites, but the taint, route and sign-in checks do not.
# .mts and .cts count in every scan, except build settings (x.config.mts) and declarations (.d.mts), which would make the row stand always.
names = [f for f in open(os.environ["REVIEW_ALL"], encoding="utf-8", errors="surrogateescape").read().split("\n") if f and f not in own]
left = {f: f[:m.end()] for f in names if (m := re.search(os.environ["REVIEW_XRE"], f))}  # file: its left-out folder
NOCODE = re.compile(r"(\.(png|jpe?g|gif|svg|ico|webp|avif|bmp|woff2?|ttf|otf|eot|mp[34]|webm|pdf|md|txt|rst|lock|map)|(^|/)(\.\w*(keep|ignore)|licen[cs]e|notice|copying))$", re.I)
def real(f): return os.path.isfile(f) and not os.path.islink(f) and os.path.getsize(f)
folders = Counter(d for f, d in left.items() if real(f) and not NOCODE.search(f))
kinds = Counter(f.rsplit(".", 1)[1] for f in names if f not in left and f.endswith((".vue", ".svelte", ".astro", ".mts", ".cts")) and not re.search(r"\.(config|d)\.[mc]ts$", f) and real(f))
quoted = [f for f in names if f.startswith('"') and not NOCODE.search(f.rstrip('"'))]  # git quotes a name with a quote, backslash or control character; no check opens it
nofile = [f for f in names if not f.startswith('"') and not os.path.isfile(f) and not os.path.islink(f)]  # a submodule, a file that is not checked out
def first3(names): return ", ".join(re.sub(r"[^\w./@+-]", "?", f)[:80] for f in names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")  # a name comes from the project: no spaces, so it cannot add a sentence
scope = [" and ".join(f"{n} .{k}" for k, n in kinds.most_common()) + " file(s) (script code almost unchecked)"] if kinds else []
scope += [f"{sum(folders.values())} file(s) left out by folder name"] if folders else []
scope += [f"{len(nofile)} path(s) without a file here (a submodule?)"] if nofile else []
scope += [f"{len(quoted)} file(s) with a quote, backslash or control character in the name"] if quoted else []
places = quoted + nofile + [f for f, _ in folders.most_common()]
scope = "not checked, so findings may be missing: " + "; ".join(scope) + (f"; places: {first3(places)}" if places else "") if scope else ""  # every count before the first name: --short cuts the row after 200 characters
if scope: rows.append(["review-scope", "", "0", "not-checked", scope])
if os.environ.get("REVIEW_WR") != "1" and os.environ.get("REVIEW_HIST") != "1":  # diff review: the commit pass adds only what the file scan did not report (same file, rule and secret hash)
    got = {(os.path.normpath(t[1]), t[3], t[5]) for t in rows if t[0] == "gitleaks" and len(t) == 6}
    rows = [t for t in rows if not (t[0] == "gitleaks-history" and len(t) == 6 and (os.path.normpath(t[1]), t[3], t[5]) in got)]
IDS = {(t[0], t[1], t[3], t[4]): set(t.pop().split(",")) for t in rows if len(t) == 6}  # hidden 6th column (advisory ids of osv-scanner and trivy rows, gitleaks secret hashes), stripped here
rows = [t for i, t in enumerate(rows) if t[3:4] != ["not-checked"] or t not in rows[:i]]  # a tool failing on N files is one not-checked row
# Triage hint, not a verdict (only big generic-api-key groups collapse, below): a secret or hidden-character finding under a sample/fixture/test/mock/docs path is usually dummy data.
FXD = re.compile(r"(^|/)(fixtures?|samples?|examples?|tests?|__tests__|testdata|mocks?|__mocks__|docs?)/", re.I)  # whole directory segment
FXB = re.compile(r"(^|[._-])(fixture|sample|example|mock|test)s?([._-]|$)", re.I)  # file name only, so test-runner/ or sample-service/ stay untagged
def fx(p): return FXD.search(p) or FXB.search(p.rsplit("/", 1)[-1])
# Test-path hint (triage order, not a verdict; the row stays): a code-pattern scanner row in a test-only file gets hint "test-path". Narrower than fx on purpose: docs/, examples/,
# samples/ and fixtures/ can ship, and so can pod_spec.py, ab_test.py or a spec/ package (spec/ counts only for Ruby *_spec.rb). A secret-class rule is never hinted (a committed secret is live
# anywhere): by name (TPS) or by numeric id (TPI: bandit and ruff hardcoded-password ids, gosec hardcoded credentials). A tool outside TPT is never hinted (fails closed).
TPT = {"semgrep", "bandit", "ruff-security", "ruff", "pyflakes", "gosec", "eslint-security", "shellcheck"}
TPP = re.compile(r"(^|/)(tests?|__tests__|testdata|__mocks__)/|(^|/)spec/(.+/)?[^/]*_spec\.rb$|(^|/)(test[_-][^/]*|[^/]*\.(test|spec)\.[a-z]+|[^/]*_test\.go|conftest\.py)$", re.I)
TPS = re.compile(r"secret|token|credential|password|api[-_]?key|hmac-key|private-key|jwt", re.I)
TPI = {"B105", "B106", "B107", "S105", "S106", "S107", "G101"}
# Value-free shape of a secret hit, read from the flagged source line (the scanners redact their own value): one of env-ref, env-default (an env read with a quoted fallback literal), marker-word (names what was seen, not that the value is safe), localhost, real-looking,
# appended as " [shape: X]". Only the class is emitted, never a byte of the line; an unreadable line gets no tag. A path never changes the class (the likely-fixture hint covers paths).
# A line holding a real-looking token (a 12+ run of [A-Za-z0-9+/_=-] mixing 3+ of lower, upper, digit, other, or a 32+ run of hex digits) is always real-looking, whatever words sit nearby.
# ponytail: heuristic, not proof. A real secret shorter than 12 chars, or mixing only 1-2 classes without being a 32+ hex run (e.g. a long lowercase-only word), still reads as marker-word/env-ref/localhost when a marker word is on its line; an identifier such as MY_LONG_SETTING_NAME_2 reads real-looking.
SHP = (("env-ref", re.compile(r"\$\{[^}\n]*\}|\bos\.environ\b|\bprocess\.env\b|\bgetenv\(")),
       ("marker-word", re.compile(r"(?i)[=:(\"']\s*<[^<>\s]{1,40}>|(?<![a-z0-9])x{3,}|changeme|\bexamples?\b|\buser(name)?:pass(word)?\b")),
       ("localhost", re.compile(r"(?i)\blocalhost\b|\b127\.0\.0\.1\b")))
@functools.lru_cache(maxsize=None)
def srcf(p):  # every line of file p, read once per path; () when unreadable
    try:
        with open(p, encoding="utf-8", errors="replace") as f: return tuple(f.readlines())
    except OSError: return ()
def srcl(p, n):  # source line n of file p (first 4000 chars); "" when unreadable
    ls = srcf(p); return ls[n - 1][:4000] if 0 < n <= len(ls) else ""
AKID = r"(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}"
def presigned_only(ln):  # True when every access-key ID on the line is the X-Amz-Credential value of a presigned URL (a key ID with no secret); any other key ID, or a second copy, keeps the row as it was
    ids = re.findall(r"\b" + AKID + r"\b", ln); return bool(ids) and ids == re.findall(r"(?i)X-Amz-Credential=(" + AKID + r")\b", ln)
def shape(p, n):
    ln = srcl(p, n)
    if re.search(r"[0-9a-fA-F]{32,}", ln) or any(sum(bool(re.search(c, m)) for c in ("[a-z]", "[A-Z]", "[0-9]", "[+/_=-]")) >= 3 for m in re.findall(r"[A-Za-z0-9+/_=-]{12,}", ln)): return "real-looking"
    c = next((k for k, r in SHP if r.search(ln)), None)
    # env-default: an env line with a quoted literal of 6+ chars left once the env var name and any ${...} are removed (os.environ.get("K", "fallback")); a fallback can be a real secret.
    if c == "env-ref" and re.search(r"([\"'])[^\"'\n]{6,}\1", re.sub(r"(?:getenv\(|environ(?:\.get\(|\[)|process\.env\[)\s*([\"'])[^\"'\n]*\1|\$\{[^}\n]*\}", "", ln)): return "env-default"
    return c or ("real-looking" if ln.strip() else None)
# Secret-row severity (gitleaks, trufflehog, detect-secrets): a deterministic rating, never a liveness test. The source line is read only to classify and is never printed.
# The rating is a structured `severity` field only (no message suffix). Token evidence beats path: a non-placeholder documented provider token, or a JWT whose claims grant service_role/admin/write, is high anywhere (a test path included).
# With no readable line (a history row, line 0) a gitleaks provider rule id (aws-access-token, github-pat, private-key, ...) alone rates high. A presigned-URL non-secret-lead row stays low. Otherwise low = fixture/test/example path or hint, or every 16+ char candidate on the line is a placeholder word, a 40/64-hex hash in hash context (lockfile/manifest/sums path, after @ or sha1:/sha256:/sha512:/md5:,
# or a key named sha*/hash/checksum/digest/integrity/commit/rev/revision/etag) or the line holds an anon-role JWT. Otherwise high when the line assigns a non-placeholder value to a credential-named key (password, secret, token, api/access/private key, auth, credential, Bearer) or carries a URL userinfo password and the value passes the CRN/CRH floor (length, Shannon bits/char), and a no-readable-line row with the gitleaks rule generic-api-key is high; medium = the rest (pure entropy, no credential context).
PROV = re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,}|" + AKID + r"|[sr]k_live_[A-Za-z0-9]{24,}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,}|glpat-[A-Za-z0-9_-]{20,}|npm_[A-Za-z0-9]{36}|-----BEGIN [A-Z ]*PRIVATE KEY")
JWTR = re.compile(r"eyJ[\w-]{8,}\.(eyJ[\w-]{8,})\.[\w-]{8,}")
PLH = re.compile(r"(?i)example|placeholder|changeme|change[-_]me|dummy|your[-_]|x{6,}|fake|sample|redacted|replace[-_]?me|insert[-_]|12345678|0{8,}")
PROVR = re.compile(r"aws-access-token|github-(?:pat|fine-grained-pat|oauth|app-token|refresh-token)|stripe-access-token|gcp-api-key|gitlab-pat|slack-[a-z-]+-token|npm-access-token|private-key")  # gitleaks rule ids for the PROV providers
HEXH = re.compile(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}")
LOCKP = re.compile(r"(^|/)([^/]*\.(lock|sum|sha256|sha512)|package-lock\.json|pnpm-lock\.yaml|[^/]*SUMS)$")
def hashctx(c, ln, path):  # candidate c is a 40/64-hex content hash only in hash context; bare hex elsewhere may be a real key
    h = c
    return bool(HEXH.fullmatch(h)) and (bool(LOCKP.search(path)) or "@" + h in ln or bool(re.search(r"(?i)(?:\b(?:sha1|sha256|sha512|md5):|\b(?:sha(?:1|224|256|384|512)?|\w*hash|checksum|digest|integrity|commit|rev|revision|etag)[\"']?\s*[:=]\s*[\"']?)" + h, ln)))
def jwt_sev(pl):  # claims of a signed JWT: a write/admin/service_role grant in role, roles, scp, scope or permissions is high (checked before anon); a bare anon role is public by design (low); any other signed JWT is medium
    import base64
    try: c = json.loads(base64.urlsafe_b64decode(pl + "=" * (-len(pl) % 4)))
    except Exception: return "medium"
    if not isinstance(c, dict): return "medium"
    if re.search(r"(?i)admin|write|service_role", json.dumps({k: c.get(k) for k in ("role", "roles", "scp", "scope", "permissions")})): return "high"
    return "low" if str(c.get("role", "")).lower() == "anon" else "medium"
CRK = r"[\w.-]*(?:pass(?:word|wd)?|pwd|secret|token|api[-_. ]?key|access[-_. ]?key|private[-_. ]?key|auth|credential)[\w.-]*[\"']?\s*[:=]\s*[\"']?"  # a credential-named key (any case/separator) up to its value
CRV = r"([^\s\"',;()]+)(?![^\s\"',;()]|\()"  # the whole value token, never a call like get_password()
CRN = 8; CRH = 3.0  # credential-context floor: min length and Shannon bits/char of the value
REFV = re.compile(r"\$\{?[\w.]+\}?\[?|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+\[?")  # an env/template ref or dotted attribute path, not a literal value
def credhi(ln, src=False):  # a non-placeholder value of a credential-named key, a Bearer token or URL userinfo password that passes the length+entropy floor
    from math import log2
    for m in [*re.finditer("(?i)" + CRK + CRV, ln), *re.finditer("(?i)bearer\\s+" + CRV, ln), *re.finditer(r"://[^/\s:@]*:([^@\s/]+)@", ln)]:
        v = m[1]
        if src and m.re.pattern.startswith("(?i)" + CRK) and ln[m.start(1) - 1] not in "\"'" and v[0] != "`" and not re.search(r"\d", v): continue  # source code: an unquoted value with no digit reads as a name
        if REFV.fullmatch(v): continue  # ponytail: a dotted literal such as my.secret.pass reads as a reference; an undotted bare token stays a literal
        if len(v) >= CRN and not JWTR.search(v) and not PLH.search(v) and not hashctx(v, ln, "") and -sum(n / len(v) * log2(n / len(v)) for n in map(v.count, set(v))) >= CRH: return True
    return False
SRC = re.compile(r"\.(go|java|kts?|cs|rs|c|h|cc|cpp|hpp|jsx?|tsx?|mjs|cjs|vue|svelte|py|rb|php|swift|scala)$", re.I)
LOC = re.compile(r"(^|/)(i18n|locales?|lang|translations?|l10n)/.*\.(json|ya?ml|po|properties|toml|xlf|arb)$", re.I)  # translation data files
VAL = re.compile(r"[:=](?:.*[^!-~])?(?=[!-~]{8})(?:(?=[!-~]*\d)(?=[!-~]*[A-Za-z])|(?=[!-~]*[A-Za-z][@#$^&*!+=~][A-Za-z])|(?=(?:[!-~]*?[a-z][A-Z]){3}))|[:=]\s*[|>][-+\d]*\s*$")  # a value that looks like a key, or a block value on the next lines
def ssev(t, d):
    ls = srcf(t[1]) if d["line"] > 0 and t[0] != "gitleaks-history" else ()  # a history row's line is from an old commit, not the working file
    ln = ls[d["line"] - 1] if 0 < d["line"] <= len(ls) else ""
    nol = t[0] == "gitleaks-history" or d["line"] <= 0  # no line to read: a history row or line 0
    if len(ln.rstrip("\n")) > 4000: ln, nol = "", True  # a minified line is not classified by content: no line
    pv = [m.group() for m in PROV.finditer(ln)]
    js = [jwt_sev(m[1]) for m in JWTR.finditer(ln)]
    hi = any(not PLH.search(x) and not (d.get("hint") == "non-secret-lead" and re.fullmatch(AKID, x)) for x in pv) or "high" in js
    if d.get("hint") == "non-secret-lead" and not hi: return "low"  # the row's own message already says low
    if hi or (not ln and PROVR.fullmatch(t[3] or "")): return "high"  # no readable line (history, line 0, minified): the rule id alone names a provider format
    if t[0] == "detect-secrets" and t[3] == "Secret Keyword" and LOC.search(t[1]) and ln and not VAL.search(ln): return "low"  # a word in a translation file
    if d.get("hint") in ("likely-fixture", "test-path") or fx(t[1]) or TPP.search(t[1]): return "low"
    if nol and t[3] == "generic-api-key": return "high"  # no readable line (history, line 0, minified): the scanner's own generic credential rule stands (fixture/test-path demoted above)
    if credhi(ln, SRC.search(t[1])): return "high"  # credential context beats format and the placeholder/anon demotions below: a real value beside a placeholder or anon JWT still ranks high
    if "medium" in js: return "medium"
    cs = [m.group() for m in re.finditer(r"[^=:\"'\s,;@/.]+", JWTR.sub(" ", ln)) if len(m.group()) >= 16 and not re.match(r"[\"']?\s*[:=]", JWTR.sub(" ", ln)[m.end():])]
    if (cs or js) and all(PLH.search(c) or hashctx(c, ln, t[1]) for c in cs): return "low"
    return "medium"  # a pure entropy hit with no credential-named key stays medium
def row(t):
    d = {"file": t[1], "line": int(t[2]) if t[2].isdigit() else 0, "rule": t[3], "message": t[4], "text": f"{t[3]}: {t[4]}", "tool": t[0]}
    if t[0] in ("gitleaks", "gitleaks-history", "trufflehog", "detect-secrets") and d["line"] > 0 and (s := shape(t[1], d["line"])):
        d["message"] += f" [shape: {s}]"; d["text"] += f" [shape: {s}]"
    # FP class 1: a secret-scanner aws-access-token hit inside a presigned URL query (X-Amz-Credential=) is a key ID with no secret: kept, tagged a low non-secret lead.
    if t[0] in ("gitleaks", "gitleaks-history", "trufflehog") and d["line"] > 0 and re.search(r"(?i)^aws|aws-access", t[3] or "") and presigned_only(srcl(t[1], d["line"])):
        d["hint"] = "non-secret-lead"; d["message"] += " [non-secret-lead: presigned-URL key id, no secret; low]"; d["text"] += " [non-secret-lead: presigned-URL key id, no secret; low]"
    # FP class 3: zizmor template-injection where every ${{ }} on the line is a non-attacker context (matrix, strategy, runner, event_name, sha, event.before) is downranked, never dropped. Step outputs and anything else keep the row as is.
    if t[0] == "zizmor" and t[3] == "template-injection" and d["line"] > 0:
        ex = re.findall(r"\$\{\{\s*(.*?)\s*\}\}", srcl(t[1], d["line"]))
        sl = srcf(t[1]); mx = re.search(r"(?i)fromjson", "".join(sl))  # a matrix built from fromJSON, or any ${{ }} inside the matrix: block, can carry attacker text: matrix.* is then not safe
        for i, l in enumerate(sl):
            if re.match(r"\s*matrix:", l):
                ind = len(l) - len(l.lstrip()); mx = mx or "${{" in l
                for l2 in sl[i + 1:]:
                    if l2.strip() and len(l2) - len(l2.lstrip()) <= ind: break
                    mx = mx or "${{" in l2
        if ex and all(re.fullmatch(r"(?:strategy|runner)\.[\w.-]+|github\.(?:event_name|sha|event\.before|event\.pull_request\.(?:head|base)\.sha)", e) or (not mx and re.fullmatch(r"matrix\.[\w.-]+", e)) for e in ex):
            d["hint"] = "low-risk-context"; d["message"] += " [downranked: low, every expression is a non-attacker context]"; d["text"] += " [downranked: low, every expression is a non-attacker context]"
    lft = "[likely-fixture:" in t[4]  # a scanner-side demotion (lf in sjson): the message already says why
    if lft or (t[0] in ("gitleaks", "gitleaks-history", "trufflehog", "invisible-chars") and fx(t[1])):  # detect-secrets is hinted only by lf, never by path alone
        d.setdefault("hint", "likely-fixture"); d["text"] += "" if lft else " [likely-fixture]"
    if t[0] == "jq" and (fx(t[1]) or re.search(r"(^|/)e2e/", t[1])): d["hint"] = "likely-fixture"  # a broken sample file ranks low; its text stays
    if "hint" not in d and t[3] != "not-checked" and t[0] in TPT and TPP.search(t[1]) and not TPS.search(t[3]) and t[3] not in TPI:
        d["hint"] = "test-path"; d["message"] += " [test-path]"; d["text"] += " [test-path]"
    if t[0] in ("gitleaks", "gitleaks-history", "trufflehog", "detect-secrets"): d["severity"] = ssev(t, d)  # a structured field only: a message suffix would break the parsers that read trailing tags
    if t[0] == "csrf-cookie" and t[3] == "csrf-samesite-only": d["severity"] = "low"
    return d
# Low-confidence buckets: generic-api-key (the low-signal rule) hits from gitleaks or gitleaks-history collapse when they are more than 3 in one group:
# under a fixture DIRECTORY per (tool, top fixture dir), tagged likely-fixture; elsewhere per (tool, file), rule generic-api-key-summary, untagged unless the file is name-only fixture-like.
# Every other rule (stripe, github-pat, openai, anthropic, private-key, ...) stays a per-row finding. REVIEW_FIXTURE_ROWS=all (or ALL, 1, true) keeps every row.
# Per-file collapse also covers bandit B101 and ruff-security S101 (both assert; its "also" lists every member line and every dropped ruff twin) and ruff F821 (undefined name, e.g. a harness's injected globals): per (tool, file) when more than 3, rule B101-summary, S101-summary or F821-summary; no fixture-dir bucket for them.
LOW = {"generic-api-key"}
FILE = {("gitleaks", "generic-api-key"), ("gitleaks-history", "generic-api-key"), ("bandit", "B101"), ("ruff-security", "S101"), ("ruff", "F821")}
opt = os.environ.get("REVIEW_FIXTURE_ROWS", "").lower() in ("all", "1", "true")
fold = os.environ.get("REVIEW_FIXTURE_ROWS", "").lower() != "secrets"  # audit_sweep.py asks for single secret rows: its stored fingerprints are one per row
def top(p):
    s = p.split("/")[:-1]; j = next(i for i, x in enumerate(s) if FXD.search(x + "/"))
    while j < len(s) and FXD.search(s[j] + "/"): j += 1
    return "/".join(s[:j]) + "/"
def summ(k, g):
    n = len(g); r = sorted((t[1], row(t)["line"]) for t in g)[:3]
    m = f"{n} generic-api-key hits under {k[1]} tagged likely-fixture (showing 3 of {n}; REVIEW_FIXTURE_ROWS=all for every row): {', '.join(f'{f}:{l}' for f, l in r)}"
    return {"file": k[1], "line": 0, "rule": "likely-fixture-summary", "message": m, "text": f"{k[0]}: {m} [likely-fixture]", "tool": k[0], "hint": "likely-fixture", "severity": sevof(g)}
def fsumm(k, g):  # k = (tool, file, "", rule): the rule names the message and the summary row
    n = len(g); L = sorted(row(t)["line"] for t in g); R = k[3]
    m = f"{n} {R} hits in this file (showing 3 of {n}; REVIEW_FIXTURE_ROWS=all for every row): {', '.join(map(str, L[:3]))}"
    if R == "F821":  # distinct backticked names in first-appearance order: first 5, "…" if more
        nm = list(dict.fromkeys(x for t in g for x in re.findall(r"`([^`]+)`", t[4])[:1])); m += f"; names: {', '.join(nm[:5])}{'…' if len(nm) > 5 else ''}"
    d = {"file": k[1], "line": L[0], "rule": f"{R}-summary", "message": m, "text": f"{k[0]}: {m}", "tool": k[0], "_lines": L}  # _lines: every member line, popped before printing
    if k[0] in ("gitleaks", "gitleaks-history"): d["severity"] = sevof(g)
    if k[0] in ("gitleaks", "gitleaks-history") and fx(k[1]): d["hint"] = "likely-fixture"; d["text"] += " [likely-fixture]"
    elif k[0] in TPT and TPP.search(k[1]): d["hint"] = "test-path"; d["message"] += " [test-path]"; d["text"] += " [test-path]"  # B101/S101/F821 are never secret-class: same hint as row()
    if R in ("B101", "S101"):  # every row this one replaces: the member rows and, for bandit, their dropped ruff twins
        d["also"] = [{"tool": k[0], "rule": R, "line": l} for l in L] + [{"tool": "ruff-security", "rule": "S101", "line": int(t[2])} for t in g if k[0] == "bandit" for _ in rk.get(tw(t, ("bandit", "B")), [])]
    return d
data = [t for t in rows if len(t) == 5]
data = list(dict.fromkeys(map(tuple, data)))  # a scanner emitting the same (tool, file, line, rule, message) twice is one row
# Same defect, two tools: (dup tool, dup rule suffix): (keep tool, keep rule). A dup row goes only when the keep row sits on the same file:line.
SUPERSEDES = {("semgrep", "github-actions-mutable-action-tag"): ("zizmor", "unpinned-uses")}
kept = {(os.path.normpath(t[1]), t[2], t[0], t[3]) for t in data}
data = [t for t in data if not any(t[0] == dt and t[3].endswith(dr) and (os.path.normpath(t[1]), t[2], kt, kr) in kept for (dt, dr), (kt, kr) in SUPERSEDES.items())]
# bandit Bnnn and ruff-security Snnn share the number (ruff's flake8-bandit port): on the same file:line the ruff twin is dropped and the bandit row is tagged. A B101-summary row is never tagged.
# A bandit row carrying a [CWE-n] tag is left to the cross-tool merge below (it folds the ruff row into the CWE group and names its rule), so the twin is not collapsed twice. Exception: the
# B101 rows of a file that collapses to B101-summary never reach that merge (real bandit rows are tagged), so their twins are dropped here and listed on the summary.
many = {} if opt else {f: n for f, n in Counter(t[1] for t in data if (t[0], t[3]) == ("bandit", "B101")).items() if n > 3}
tw = lambda t, p: (os.path.normpath(t[1]), t[2], t[3][1:]) if t[0] == p[0] and re.fullmatch(p[1] + r"\d+", t[3]) else None
bk = {k for k in (tw(t, ("bandit", "B")) for t in data if not re.search(r"\[CWE-\d+[],]", t[4]) or (t[3] == "B101" and t[1] in many)) if k}
rk = {}  # twin key -> the ruff rows to be dropped; their rule and message ride on the kept bandit row as "also" (rows carry no severity or CWE field, so there is nothing else to carry)
for t in data:
    if tw(t, ("ruff-security", "S")) in bk: rk.setdefault(tw(t, ("ruff-security", "S")), []).append(f"ruff-security {t[3]}: {t[4]}")
data = [t for t in data if tw(t, ("ruff-security", "S")) not in bk]
SV = {"low": 0, "medium": 1, "high": 2}
sevof = lambda g: max((row(t)["severity"] for t in g), key=SV.get)  # a collapsed group carries its highest member severity
key = lambda t: not opt and fold and t[0] in ("gitleaks", "gitleaks-history") and t[3] in LOW and FXD.search(t[1]) and row(t)["severity"] != "high" and (t[0], top(t[1]))  # a high row is never collapsed
fkey = lambda t: not opt and (fold or t[3] not in LOW) and (t[0], t[3]) in FILE and row(t).get("severity") != "high" and (t[0], t[1], "", t[3])
groups = {}
for t in data:
    if key(t): groups.setdefault(key(t), []).append(t)
    elif fkey(t): groups.setdefault(fkey(t), []).append(t)
out, done = [], set()
for t in data:
    k = key(t) or fkey(t)
    if not k or len(groups[k]) <= 3: out.append(row(t))
    elif k not in done: done.add(k); out.append(summ(k, groups[k]) if key(t) else fsumm(k, groups[k]))
# CLI operator input: a semgrep path-traversal / path-join row in a file that reads sys.argv, argparse or process.argv, uses no request object and imports no HTTP framework is the operator typing a path, not an attacker: hint cli-operator-input, hint only, severity untouched.
HTTPF = re.compile(r"(?m)^\s*(?:import|from)\s+(?:flask|django|fastapi|starlette|aiohttp|bottle|tornado|sanic|falcon|pyramid|cherrypy|http\.server)\b|(?:require\(|from\s+|import\s+)['\"](?:express|koa|fastify|hapi|@hapi/hapi|http|https|node:http|node:https)['\"]|^\s*\"net/http\"")
CLIIN = re.compile(r"\bsys\.argv\b|\bargparse\b|\bprocess\.argv\b"); REQIN = re.compile(r"\b(?:request|req)\.(?:args|form|json|query|params|body|GET|POST|files|headers|cookies)\b")
def addhint(r, h): r["hint"] = f"{r['hint']}; {h}" if r.get("hint") else h
cli = {}
for r in out:
    if r["tool"] == "semgrep" and re.search(r"path[-_]?(?:traversal|join)", r["rule"], re.I):
        if r["file"] not in cli:
            try: src = open(r["file"], encoding="utf-8", errors="replace").read()
            except OSError: src = ""
            cli[r["file"]] = bool(CLIIN.search(src)) and not HTTPF.search(src) and not REQIN.search(src)
        if cli[r["file"]]:
            addhint(r, "cli-operator-input")  # hint only: the file-wide read can misfire (a handler with an argparse __main__, a helper called from web code), so severity and the CWE tag stay the scanner's
# Cross-tool duplicate: bandit, ruff-security (the S rules are bandit's B rules, same number), semgrep and gosec rows on the same file:line with the same CWE (the "[CWE-n]" tag their own metadata gave the row) are one defect: one row is kept (the first tool in DUPT order), its tools list names every tool, its also list holds each merged row's tool and rule (so per-tool attribution survives), and its message the others' rules. A ruff-security row takes the CWE of a bandit row on that line with the matching id. A row with no tag never merges.
DUPT = ("semgrep", "bandit", "ruff-security", "gosec")
dk = lambda r: (os.path.normpath(r["file"]), r["line"])
bcwe = {(*dk(r), r["rule"]): m[1] for r in out if r["tool"] == "bandit" and r["line"] > 0 and (m := re.search(r"\[CWE-(\d+)[],]", r["message"]))}
dg, dcut = {}, set()
for r in sorted((r for r in out if r["tool"] in DUPT and r["line"] > 0), key=lambda r: DUPT.index(r["tool"])):
    m = re.search(r"\[CWE-(\d+)[],]", r["message"]); c = m[1] if m else bcwe.get((*dk(r), "B" + r["rule"][1:])) if r["tool"] == "ruff-security" else None
    if c: dg.setdefault((*dk(r), c), []).append(r)
RK = {"info": 0, "low": 0, "warning": 1, "medium": 1, "high": 2, "error": 2, "critical": 3}
for g in dg.values():
    if len({r["tool"] for r in g}) > 1:
        sv = [x for x in (re.search(r"\[CWE-\d+, (\w+)\]", r["message"]) for r in g) if x]
        if len(sv) > 1:  # keep the highest severity any merged row carried
            hi = max((x[1] for x in sv), key=lambda v: RK.get(v, 0)); lo = g[0]["message"]
            g[0]["message"] = re.sub(r"(\[CWE-\d+), \w+\]", lambda m: f"{m[1]}, {hi}]", lo, count=1); g[0]["text"] = g[0]["text"].replace(lo, g[0]["message"])
        g[0]["tools"] = sorted({r["tool"] for r in g}); g[0]["also"] = [{"tool": r["tool"], "rule": r["rule"]} for r in g[1:]]; sfx = " [also reported by: " + ", ".join(f"{r['tool']} {r['rule']}" for r in g[1:]) + "]"
        g[0]["message"] += sfx; g[0]["text"] += sfx; dcut |= {id(r) for r in g[1:]}
out = [r for r in out if id(r) not in dcut]
# Twin collapse (bandit Bnnn + ruff-security Snnn, same file:line): the bandit row carries the dropped ruff rows as "also".
for r in out:
    a = rk.get(tw((r["tool"], r["file"], str(r["line"]), r["rule"]), ("bandit", "B")))
    if a: r["also"] = r.get("also", []) + a; r["message"] += " [corroborated: bandit+ruff]"; r["text"] += " [corroborated: bandit+ruff]"
# Weak-hash rows carry CWE-328; two noisy kinds of row become leads (row_grade.py). After the merges above, so a second tool's claim is visible.
import importlib.util
try:
    gs = importlib.util.spec_from_file_location("row_grade", os.path.join(os.environ["HERE"], "row_grade.py")); gsm = importlib.util.module_from_spec(gs); sys.dont_write_bytecode = True; gs.loader.exec_module(gsm)
except Exception:  # a half updated installation or a copied script: the rows keep their grade, none is lost
    print("review_checks: not run: row-grade (row_grade.py missing or not loadable)", file=sys.stderr)
else:
    gsm.grade(out, sys.argv[2].split())
# Suppression comments. semgrep, bandit, ruff-security and zizmor run with their own suppression handling off, so a row on such a line is here; the closing step counts the rows the code asks to hide.
# Reason text on the comment marks the row low ("suppressed-with-reason"), in diff mode only when the reviewed diff adds neither the row's line nor the comment's (and the file equals HEAD), so
# a change cannot lower its own findings; --full reviews no diff, so there a reason always lowers. Command-injection rows marked low on one line also collapse across the semgrep, bandit and
# ruff twins: the first tool in DUPT order keeps the row, the rest ride in "also".
CMDI = re.compile(r"B60[2-7]|S60[2-7]|shell-true|command-injection|dangerous-(?:subprocess|system-call)|os-system|subprocess-injection")
ud = sys.argv[11]  # `git diff -U0` of BASE...HEAD; "" under --full/--history or when a git read above failed (no "new" key, nothing marked low)
dirty, adds = set(), None
if ud:
    dirty = {e[3:] for e in open(sys.argv[12], "rb").read().decode("utf-8", "replace").split("\0")}  # "XY path" entries: files with a staged or working-tree change, or untracked
    adds, cur, inh = {}, None, False  # adds: file -> [(first line, count)] of added lines; cur: the file whose hunks are being read; inh: past its first hunk header, where a "+++ " line is content
    for l in open(ud, encoding="utf-8", errors="replace"):
        if l.startswith("diff --git "): cur, inh = None, False
        elif l.startswith("@@ "):
            inh = True; m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", l)
            if cur and m: adds[cur].append((int(m[1]), 1 if m[2] is None else int(m[2])))  # "+N" is one line, "+N,0" none
        elif not inh and l.startswith("+++ b/"): cur = l[6:].rstrip("\n").split("\t")[0]; adds[cur] = []  # git adds a tab after a name with a space; a quoted name or /dev/null leaves cur unset
def old(f, lines):  # True when the reviewed diff adds none of these lines of f; unknown added lines or a working copy that differs from HEAD read as False
    if os.environ.get("REVIEW_WR") == "1": return True
    f = os.path.relpath(f)
    return adds is not None and f not in dirty and not any(a <= l < a + c for l in lines for a, c in adds.get(f, ()))
def ask(tool, ru, f, n):  # (comment line, lowers) when a comment asks that tool to hide rule ru on line n of f, else None; lowers needs reason text
    # ponytail: only the row's own line (and the comment line above it for semgrep) is read, so a comment elsewhere in a multi-line statement is not counted
    rs = lambda s: bool(re.match(r"[-:;#\s]*[A-Za-z][^\n]{7,}", s)); cs = lambda s: re.split(r"[,\s]+", s.strip()); ln = srcl(f, n)
    if tool in ("ruff-security", "bandit"):
        m = re.search(r"#\s*(?i:noqa)\b(?:\s*:\s*((?:[A-Z]+\d+[,\s]+)*[A-Z]+\d+))?(.*)", ln); sc = "S" + ru[1:] if tool == "bandit" else ru
        if m and (not m[1] or any(sc.startswith(c) for c in cs(m[1]))): return n, bool(m[1]) and rs(m[2])
        if tool == "ruff-security":
            return next(((i, False) for i, l in enumerate(srcf(f), 1) if re.match(r"\s*#\s*(?:ruff|flake8)\s*:\s*(?i:noqa)\b", l)), None)
    tn = tool == "semgrep" and re.search(r"injection|taint", ru)
    if tool == "bandit" or (tool in ("semgrep", "gosec") and CMDI.search(ru) and not tn):
        m = re.search(r"#\s*nosec\b:?(?:[ \t]+((?:B\d+[,\s]*)+))?(.*)", ln)
        if m and (not m[1] or any((c == ru) if tool == "bandit" else re.fullmatch(r"B60[2-7]", c) for c in cs(m[1]))): return n, rs(m[2])
    if tool == "semgrep":
        for i, l in ((n, ln), (n - 1, srcl(f, n - 1))):
            m = re.search(r"(?i)\bnosem(?:grep)?\b(?::[ \t]*([\w.,-]+))?(.*)", l)
            if not m or (i != n and not re.match(r"\s*(?:#|//|/\*|\*|<!--|--)", l)): continue
            ids = [x for x in (m[1] or "").split(",") if x]
            if not ids or any(ru.endswith(x) or x.endswith(ru) for x in ids): return i, rs(m[2]) and bool(ids or not tn)
    if tool == "zizmor":
        m = re.search(r"#\s*zizmor:\s*ignore\[([^\]]*)\](.*)", ln)
        if m and ru in cs(m[1]): return n, rs(m[2])
    return None
sg, hidden = {}, 0
for r in sorted(out, key=lambda r: DUPT.index(r["tool"]) if r["tool"] in DUPT else len(DUPT)):
    if r["rule"] == "not-checked" or r["line"] <= 0 or r["file"] in ("", "-"): continue
    also = [(a["tool"], a["rule"]) if isinstance(a, dict) else tuple(a.split(":", 1)[0].split(" ", 1)) for a in r.get("also", [])]
    also = list(dict.fromkeys(also))  # a summary row lists one entry per replaced line
    hits = [h for l in r.get("_lines", [r["line"]]) for t, ru in [(r["tool"], r["rule"]), *also] if (h := ask(t, ru, r["file"], l))]
    hidden += bool(hits)
    if "_lines" in r or not any(low and old(r["file"], (r["line"], l)) for l, low in hits): continue  # a per-file summary row is counted, never lowered
    # A bundled rule keeps its weight when its row is merged with a bandit or ruff row: "# nosec" and "# noqa" speak for those tools only, so the comment has to cover the bundled rule itself.
    if any(ru.startswith("perun.") and not ((h := ask(t, ru, r["file"], r["line"])) and h[1] and old(r["file"], (r["line"], h[0]))) for t, ru in [(r["tool"], r["rule"]), *also]): continue
    if CMDI.search(r["rule"]): sg.setdefault(dk(r), []).append(r)
    else: r["hint"] = "suppressed-with-reason"; r["message"] += " [suppressed-with-reason: low]"; r["text"] += " [suppressed-with-reason: low]"
scut = set()
for g in sg.values():
    k = g[0]; k["hint"] = "suppressed-with-reason"; sfx = " [suppressed-with-reason: low]"
    if len(g) > 1: k["also"] = k.get("also", []) + [x for r in g[1:] for x in [{"tool": r["tool"], "rule": r["rule"]}] + r.get("also", [])]; k["tools"] = sorted({r["tool"] for r in g}); sfx = " [suppressed-with-reason: low; also reported by: " + ", ".join(f"{r['tool']} {r['rule']}" for r in g[1:]) + "]"
    k["message"] += sfx; k["text"] += sfx; scut |= {id(r) for r in g[1:]}
out = [r for r in out if id(r) not in scut]
# Byte-identical copies (--full only): rows with the same (tool, rule, line, file content hash, message, file name) in different directories (the same file name keeps unrelated empty or stub files apart) are one row on the first path; its hint names the others ("also: a, b").
if os.environ.get("REVIEW_WR") == "1":
    import hashlib
    hs, cg0, dcut = {}, {}, set()
    for r in out:
        if r["rule"] == "not-checked" or "_lines" in r or r["line"] <= 0 or r["file"] in ("", "-"): continue  # file-level rows (line 0) name their own file, so each copy keeps one
        if r["file"] not in hs:
            try: hs[r["file"]] = hashlib.sha256(open(r["file"], "rb").read()).hexdigest()
            except OSError: hs[r["file"]] = None
        if hs[r["file"]]: cg0.setdefault((r["tool"], r["rule"], r["line"], hs[r["file"]], r["message"], os.path.basename(r["file"]), bool(fx(r["file"]))), []).append(r)  # a fixture copy and a src copy are never one row.
    for g in cg0.values():
        o = [r for r in g[1:] if os.path.normpath(r["file"]) != os.path.normpath(g[0]["file"])]
        if o:
            if "severity" in g[0]: g[0]["severity"] = max((r.get("severity", "low") for r in g), key=SV.get)  # the kept copy carries the highest severity of the group
            ps = list(dict.fromkeys(os.path.normpath(r["file"]) for r in o)); h = "also: " + ", ".join(ps); addhint(g[0], h); g[0]["text"] += f" [{h}]"; dcut |= {id(r) for r in o}
    out = [r for r in out if id(r) not in dcut]
# Exploitation order (opt-in, it queries CISA KEV and FIRST EPSS: REVIEW_EXPLOIT_RANK=1): SCA rows (osv-scanner, grype, trivy, retire) with a CVE id are annotated and ordered KEV first, then EPSS percentile descending, none dropped; a failed lookup adds a not-checked row, never a silent default (scripts/exploit_rank.py). Runs before the dedup below, which needs the original messages that key IDS.
if os.environ.get("REVIEW_EXPLOIT_RANK") == "1":
    import importlib.util
    try:
        xr, dc = (importlib.util.module_from_spec(s) for s in [importlib.util.spec_from_file_location(n, os.path.join(os.environ["HERE"], n + ".py")) for n in ("exploit_rank", "dependency_currency")])
        for m in (xr, dc): m.__spec__.loader.exec_module(m)
        xn = xr.rank(out, IDS, dc.net.json)
    except Exception as e: xn = f"NOT RUN: exploit_rank failed to load ({type(e).__name__}: {e}); SCA rows stay in tool order, no exploitation ordering"
    if xn: out.append({"file": "", "line": 0, "rule": "not-checked", "message": xn, "text": "not-checked: " + xn, "tool": "exploit-rank"})
# Same advisory, two scanners: osv-scanner (GHSA id + aliases) and trivy (CVE id + VendorIDs) dependency rows (line 0) with the same file, pkg@version and intersecting advisory ids are one row: the highest severity wins (tie: osv-scanner), "also" and the suffix name the others.
SR = {"unrated": -1, "low": 0, "medium": 1, "high": 2, "critical": 3}
dp = {}
for r in out:
    m = re.match(r"(\w+): (\S+@\S*): ", r["message"]); k = (r["tool"], r["file"], r["rule"], r["message"])
    if r["line"] == 0 and m and k in IDS: dp.setdefault((os.path.normpath(r["file"]), m[2]), []).append([r, IDS[k] | {r["rule"]}, SR.get(m[1], -1)])
dcut = set()
for b in dp.values():
    cl = []  # [id set, entries]; a row joins (and bridges) every cluster its ids intersect
    for e in b:
        hit = [c for c in cl if c[0] & e[1]]; cl = [c for c in cl if c not in hit]
        cl.append([e[1].union(*(c[0] for c in hit)), [x for c in hit for x in c[1]] + [e]])
    for _, c in cl:
        if len(c) > 1:
            g = [max(c, key=lambda x: (x[2], x[0]["tool"] == "osv-scanner"))[0]]; g += [x[0] for x in c if x[0] is not g[0]]
            g[0]["tools"] = sorted({r["tool"] for r in g}); g[0]["also"] = [{"tool": r["tool"], "rule": r["rule"]} for r in g[1:]]
            sfx = " [also reported by: " + ", ".join(f"{r['tool']} {r['rule']}" for r in g[1:]) + "]"; g[0]["message"] += sfx; g[0]["text"] += sfx; dcut |= {id(r) for r in g[1:]}
out = [r for r in out if id(r) not in dcut]
# Scope tag: an osv-scanner/trivy dependency row (line 0) whose pkg@version is reachable only via devDependencies in its npm lockfile (scripts/dep_scope.py) gets " (scope: dev)". Prod, unknown or unparseable stay untagged; severity and row count never change.
import importlib.util
ds = importlib.util.spec_from_file_location("dep_scope", os.path.join(os.environ["HERE"], "dep_scope.py")); dsm = importlib.util.module_from_spec(ds); dsc = {}
try: ds.loader.exec_module(dsm)
except Exception: dsm = None
for r in out:
    m = re.match(r"(\w+): (\S+@\S*): ", r["message"])
    if dsm and r["line"] == 0 and r["tool"] in ("osv-scanner", "trivy") and m:
        if r["file"] not in dsc:
            try: dsc[r["file"]] = dsm.dev_only(r["file"])
            except Exception: dsc[r["file"]] = set()
        if m[2] in dsc[r["file"]]: r["message"] += " (scope: dev)"; r["text"] += " (scope: dev)"
# Corroboration: when different tools flag the same normalized file:line, every such row gets a "tools" list and a " [corroborated by: ...]" suffix. No row is dropped or merged. secret-exposure (derived from the gitleaks report, not an independent scan), not-checked, summary, line<=0 and per-file-summary rows are skipped.
# Tools that are one engine, so their agreeing is no second opinion: ruff-security is bandit's rules ported; njsscan and mobsfscan run semgrep; Opengrep is its fork. docs/tool-coverage.md is written from this line.
SAME_ENGINE = {"ruff-security": "bandit", "njsscan": "semgrep", "mobsfscan": "semgrep", "opengrep": "semgrep", "gitleaks-history": "gitleaks"}
def engines(ts): return {SAME_ENGINE.get(t, t) for t in ts}
cg = {}
for r in out:
    if r["rule"] != "not-checked" and not r["rule"].endswith("-summary") and r["line"] > 0 and r["file"] not in ("", "-") and "_lines" not in r and r["tool"] != "secret-exposure": cg.setdefault((os.path.normpath(r["file"]), r["line"]), []).append(r)
for g in cg.values():
    ts = sorted({r["tool"].removesuffix("-history") for r in g})  # gitleaks and gitleaks-history are one scanner
    if len(engines(ts)) > 1:
        for r in g: r["tools"] = ts; sfx = f" [corroborated by: {', '.join(ts)}]"; r["message"] += sfx; r["text"] += sfx
# Reading order, because a host may cut long output: rows about the whole run, access, secret and injection leads, everything unknown, a closed list of style rules, then the other
# not-checked rows; inside a class a test-path or fixture row goes last. The sort is stable and its key never uses "new" or the line: the recurring sweep numbers equal rows in arrival order.
LEADT = {"gitleaks", "gitleaks-history", "trufflehog", "detect-secrets", "secret-exposure", "route-auth", "privileged-route", "tenant-scope", "ownership", "csrf-cookie", "agent-injection", "sql-policy"}
LEADR = re.compile(r"secret|token|passw|credential|api[-_]?key|private[-_]?key|jwt|auth|access|inject|sql|xss|travers|ssrf|deserial|eval|exec|command|shell|subprocess|redirect|idor|ssti|xxe|pickle|yaml[-_.]?load|torch-load|trust-remote-code|prototype-pollution|parser-code|filename|orm-where|mass-assignment|signature|^hidden-unicode$|^[BS](10[2567]|30[127]|506|6\d\d|70\d)$|^G(107|20\d|70\d|710)$", re.I)
STYLE = {"ruff": re.compile(r"(E[1247]\d\d|F40\d|F541|F811|F841|I001|UP\d+|G\d+)$"), "actionlint": re.compile(r"(shellcheck|pyflakes|shell-name|deprecated-commands)$"), "ansible-lint": re.compile(r"command-instead-of-"), "pyflakes": re.compile(r"(F40\d|F541|F811|F841)$"), "shellcheck": re.compile(r"SC(1090|1091|2004|2006|2034|2129|2155|2164|2181)$"),
         "bandit": re.compile(r"B101(-summary)?$"), "ruff-security": re.compile(r"S101(-summary)?$")}
DEPT = ("osv-scanner", "trivy", "grype", "retire", "dep-scan", "dep-currency", "npm", "pnpm", "pip-audit", "govulncheck", "cargo-audit", "bundler-audit")
def lead_rank(r):
    t, u = r["tool"], r["rule"]
    if t == "review-scope": c = 0
    elif u == "not-checked": c = 4
    elif t in STYLE and STYLE[t].match(u): c = 3
    elif t == "trivy" and u.islower(): c = 1  # a secret rule id; trivy advisory and misconfiguration ids are upper case
    elif t in DEPT or t == "migration-lock" or u.startswith(("CVE-", "GHSA-")): c = 2  # an advisory or package name, and a migration-lock "sql-" table-lock rule, is not a lead word
    else: c = 1 if t in LEADT or LEADR.search(u) else 2
    return c, bool(re.search(r"test-path|likely-fixture", r.get("hint") or ""))
out.sort(key=lead_rank)
ML = [r.pop("_lines", None) for r in out]  # per-file summary rows: every member line; popped here in every mode so the key never prints
if ud and os.environ.get("REVIEW_HIST") != "1":  # --history and --full-history carry no "new" key
    for r, ml in zip(out, ML):  # a row in a dirty file is null (unknown); else file-level rows (line 0, no file) are never new; a per-file summary is new when any member line is added; every path is read relative to the repo root, as the tools print it ("./x", absolute)
        f = os.path.relpath(r["file"]) if r["file"] not in ("", "-") else None
        if r["tool"] in ("gitleaks-history", "secret-exposure") and r["rule"] != "not-checked": r["new"] = True; continue  # from a commit of this diff, even when the file is gone
        hit = [r["line"]] if ml is None else ml
        delta = r["tool"] == "route-auth" and r["rule"] != "not-checked" and r["line"] > 0  # mdelta kept only rows the base does not have, on any line
        r["new"] = None if f in dirty else delta or any(l > 0 and f is not None and a <= l < a + c for l in hit for a, c in adds.get(f, ()))
        if ml is not None and f is not None and f not in dirty:  # added member lines past the 3 shown are named, so the summary says why it is new
            ext = [l for l in ml[3:] if l > 0 and any(a <= l < a + c for a, c in adds.get(f, ()))]
            if ext:
                old = r["message"]; r["message"] += f"; added: {', '.join(map(str, ext))}"; r["text"] = r["text"].replace(old, r["message"], 1)
# Agreement tier: two independent engines (SAME_ENGINE above) on one file, within 3 lines, with a CWE in common (a secret scanner's CWE is 798) make each row "corroborated".
# Corroborated rows are listed first; rows are only tagged and moved, none added or dropped. The suffix is the one audit_sweep.norm strips.
def cwes_of(r): return ["798"] if r["tool"] in ("gitleaks", "gitleaks-history", "trufflehog", "detect-secrets") else sorted(set(re.findall(r"\[CWE-(\d+)[],]", r["message"])))
near = {}
for r in out:
    if r["line"] > 0 and "_lines" not in r and not r["rule"].endswith("-summary"):
        for c in cwes_of(r): near.setdefault((os.path.normpath(r["file"]), c), []).append(r)
tiered = {}
for g in near.values():
    for r in g:
        ts = {t for x in g if abs(x["line"] - r["line"]) <= 3 for t in [x["tool"], *(a["tool"] for a in x.get("also", []))]}  # not "tools": it also counts a same-line row about something else
        if len(engines(ts)) > 1:
            r["tier"], r["tools"] = "corroborated", sorted({t.removesuffix("-history") for t in ts} | set(r.get("tools", ())))
            tiered[id(r)] = r
for r in tiered.values():
    if "[corroborated by: " not in r["message"] and "[also reported by: " not in r["message"]:
        sfx = f" [corroborated by: {', '.join(r['tools'])}]"; r["message"] += sfx; r["text"] += sfx
out.sort(key=lambda r: 0 if r["tool"] == "review-scope" else 1 if r.get("tier") else 2)  # stable
sys.dont_write_bytecode = True; sys.path.insert(0, os.environ["HERE"])
try: from dep_risk import redact  # every row of every tool passes here: no sign-in in an address may print
except ImportError: redact = lambda s: "[text withheld: dep_risk.py is missing, so a sign-in could not be taken out]" if re.search(r"//|\\/\\/|[?&;#][^=\s]*=|u0026|_auth|_password", s, re.I) else s
for r in out: r["message"], r["text"] = redact(r["message"]), redact(r["text"])
print(json.dumps(out, indent=1))
n = len(out); nc = sum(r["rule"] == "not-checked" for r in out)  # not-checked rows are unchecked surface, so they are counted apart from findings
dg, w1 = sys.argv[5].split(), sys.argv[6].split()  # lease full: "1 worker" only for tools whose single-worker flag ran; "nice 19" only when nice worked
def lab(t):
    b = t.split("(")[0]
    return t + (f" (degraded: lease full{', nice 19' if sys.argv[7] == '1' else ''}{', 1 worker' if b in w1 else ''})" if b in dg else "")
print(f"review_checks: {n - nc} findings; {sys.argv[4]} files excluded; analyzers ran: {', '.join(lab(t) for t in sys.argv[2].split()) or 'none'}; skipped (not installed): {', '.join(sys.argv[3].split()) or 'none'}", file=sys.stderr)
if scope: print(f"review_checks: {redact(scope)}", file=sys.stderr)
if nc: print(f"review_checks: {nc} not-checked row(s) (surface a tool did not cover, not findings; those files were not read, so no verdict covers them)", file=sys.stderr)
if ud and os.environ.get("REVIEW_HIST") != "1":
    k = sum(r["new"] is None for r in out)
    print(f"review_checks: {sum(r['new'] is True for r in out)} of {n} rows are on lines this diff adds" + (" or new to route-auth" if any(r["new"] and r["tool"] == "route-auth" for r in out) else "") + (f", {k} unknown (file differs from HEAD)" if k else ""), file=sys.stderr)
# "ran X / wired Y": wired = scanners with work in this run (their files matched); fixable = wired and either missing or running without a cache a provision warms.
# argv[10] (shellcheck, ruff/pyflakes, gitleaks-history) is wired too, but provision_tools.sh cannot install it, so it is never fixable.
wired = sys.argv[8].split()
allw = wired + sys.argv[10].split()
ranned = {t.split("(")[0] for t in sys.argv[2].split()}
notrun = [t for t in allw if t not in ranned or (t not in ("semgrep", "trufflehog") and t + "(errors)" in sys.argv[2].split())]  # a half-read scan stays "not run" for a gate that reads the record
partial = list(dict.fromkeys(t for t in sys.argv[2].split() if "(" in t))  # ran with a narrower scope: "trivy(secret-only)", "semgrep(errors)"
fixset = set(sys.argv[3].split()) | {g.split(" (")[0] for g in sys.argv[9].split("; ")}
if "semgrep(bundled-only)" in partial: fixset.add("semgrep")  # the p/default pack did not load (already reported under NOT RUN): a provisioned snapshot fixes it
fixable = [t for t in wired if t in fixset]
# a DIR makes the provision re-download the osv DB for this repo's ecosystems: a bare --print sees any one ecosystem's zip as warm and may emit nothing
prov = f"bash {os.environ['HERE']}/provision_tools.sh --print" + (f" {shlex.quote(os.getcwd())}" if "osv-scanner" in fixable else "")
if hidden: print(f"review_checks: {hidden} rows shown although the code asks to hide them", file=sys.stderr)
print(f"review_checks: ran {len(allw) - len(notrun)} / wired {len(allw)} scanners" + (f"; not run: {', '.join(notrun)}" if notrun else "")
      + (f"; partial: {', '.join(partial)}" if partial else "") + (f"; fixable: {', '.join(fixable)} (run: {prov})" if fixable else ""), file=sys.stderr)
try:  # best effort: the sandbox may deny the write; perun_doctor.py reads this record
    with open(os.environ["REVIEW_STATE"], "w") as f:
        json.dump({"ts": int(time.time()), "wired": allw, "not_run": notrun, "fixable": fixable, "partial": partial}, f)
except OSError:
    pass
PY
echo "review_checks: NOT RUN: ${nr:-none}" >&2
[ ! -s "$td/hyg" ] || echo "review_checks: hygiene: $(awk '{n+=$1} END{print n}' "$td/hyg") rows hidden (--hygiene shows them)" >&2
[ -z "$gap" ] || echo "review_checks: missing tools: $gap" >&2
[ -z "$ld" ] || { exec >&3; python3 -I "$here/lead_summary.py" $person "$ld/leads.json" "$root" "$(grep -c . "$td/files" || true) files$([ "$nex" = 0 ] || echo ", $nex excluded (vendored, build and similar folders)")$([ ! -s "$td/hyg" ] || echo "; $(awk '{n+=$1} END{print n}' "$td/hyg") low-value rows hidden (--hygiene shows them)")" "$ran" "$missing" "$nr"; }
done_=1
