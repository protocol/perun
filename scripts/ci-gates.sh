#!/usr/bin/env bash
#
# ci-gates.sh — production helper enforcing this repo's documented gates.
#
# scripts/test-ci-gates.sh pins this contract; keep the two in sync. Every
# subcommand FAILS CLOSED: a missing input, an empty policy, or a real violation
# exits non-zero. There is deliberately no `|| true`, no always-success
# fallback, and no pipeline that swallows the exit status of the real work — the
# caller (CI, or the harness) sees the true result.
#
# Subcommands:
#   privacy --banlist <file> <path...>   scan paths for banned patterns (files only, never content)
#   routing [--max-bytes N] <skill-dir>  every references/*.md routed from SKILL.md; SKILL.md over N bytes FAILS (no allowlist)
#   version <root>                       VERSION is byte-exact ASCII core semver; first CHANGELOG heading announces it
#   install --src <dir> --dest <dir> --mode <claude|minimal|full|codex|overlays|gates|recommend>
#                                        run the real installer, then verify vendored docs are real (not placeholders)
#   enumeration <root>                   every shipped skill is present in all five hand-maintained lists
#   size --config <file> <root>          every shipped SKILL.md/references/*.md is within its frozen size-budgets.tsv byte budget
#   size-ratchet --base <ref> --config <file> <root>
#                                        no size-budgets.tsv row may increase vs <ref> without a `size-budget-raise:` marker (fail closed on unresolvable base)
#   bench-size --config <file> <root>    tracked files and bytes of the raw benchmark folder and of docs stay at or under the baseline unless a dated acknowledgement row raises it
#   fragments [--config <file>] <dir>    every <dir>/*.md changelog fragment: its `size-budget-raise:` lines are the exact marker size-ratchet greps (path a row of <file>), no "## " heading
#   binaries <root>                    no git-tracked file at a banned image/media/archive/build-output extension (allowlist: scripts/binaries-allowlist.tsv)
#   mustload --config <file> <root>      every SKILL.md load-map archetype's MUST-LOAD token-est total is within its frozen mustload-budgets.tsv ceiling; the Phase 0-2 floor equals its pin exactly, and every " when " ref is a pinned phase-conditional row
#   rules --baseline <file> [--base <ref>] [--list] <root>
#                                        every MUST/NEVER/ALWAYS (or bold "Never") rule line in a SKILL.md or AGENTS.md (where a repeated rule number also fails) must sit in a paragraph that names a mechanism (scripts/, ci-gates, evals, hook) or says "advisory"; unenforced rules not in the baseline FAIL (ratchet); --base: baseline rows added vs <ref> need a `rule-baseline-raise:` commit marker
#   tests-wired --allowlist <file> <root>
#                                        every scripts/test_*.py and scripts/test-*.sh is run by CI (named in scripts/ci-tests.d/*.sh, .github/workflows/*.yml or a test they run) or listed in <file> with a reason; a stale row FAILS
#   rails [--audit] <root>               every guard/hook script (name ends _guard/_gate/_cap/_hook, or a hook template wires it) carries `# rail: owner=..., why=..., review=YYYY-MM-DD`; a missing or empty field or a bad date FAILS; --audit lists rails past their review date (never removes one)
#   guard-registry --registry <file> [--report [--days N]] <root>
#                                        every hook a shipped template runs or install.sh writes under .githooks/, and every subcommand here, has one row (owner role, reason, review-by date) in <file>; a missing row, an empty reason, a bad date or a row for a guard that is gone FAILS; --report (read-only) lists rows past review-by and guards with no fire in N days, `unknown` where there is no fire log
#
set -euo pipefail

# This repo's own root (one level up from this script) — used only to locate
# canonical shipped-skill scripts this helper delegates to (e.g.
# `binaries` -> deep-code-review/scripts/binaries_gate.py), independent of
# whatever <root>/<path> a subcommand is asked to SCAN.
CI_GATES_REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

die() { printf 'ci-gates: %s\n' "$*" >&2; exit 1; }

# collect_patterns <file> — append each actionable banlist pattern (non-blank
# line whose first non-space char is not '#') from <file> to the caller's
# `patterns` array. Bash's dynamic scoping makes that caller-local array visible
# here, so both the committed primary banlist and its optional sibling local
# override funnel through one collector.
# frozen_pinned FILE REPO_RELATIVE_PATH: true if scripts/secret-scan-allow.txt pins that path and FILE still hashes to the pin.
frozen_pinned() {
  local want
  # awk-v-ok: one repo-relative path
  want="$(awk -v p="$2" '$2 == p { print $1 }' "$(dirname "${BASH_SOURCE[0]}")/secret-scan-allow.txt")"
  [ -n "$want" ] && [ "$(shasum -a 256 <"$1" | cut -d' ' -f1)" = "$want" ]
}

# Patterns under a "# --- Secret" or "# --- Hard-coded credential" header also join `secret_pats`: a file hit there is re-checked and
# dropped when every match's own text looks like a placeholder (secret_scan.py PLACEHOLDER). Names and PII patterns are never relaxed.
collect_patterns() {
  local _line _trimmed _sec=0
  while IFS= read -r _line || [ -n "$_line" ]; do
    _trimmed="${_line#"${_line%%[![:space:]]*}"}"   # strip leading whitespace
    case "$_trimmed" in
      '# --- Secret'*|'# --- Hard-coded credential'*) _sec=1; continue ;;
      '# ---'*) _sec=0; continue ;;
      ''|'#'*) continue ;;
    esac
    patterns+=("$_trimmed")
    [ "$_sec" -eq 0 ] || secret_pats+=("$_trimmed")
  done < "$1"
}

usage() {
  cat >&2 <<'EOF'
ci-gates.sh — enforce the deep-code-review repo's documented gates.

Usage:
  ci-gates.sh privacy --banlist <file> <path...>
  ci-gates.sh routing [--max-bytes N] <skill-dir>
  ci-gates.sh version <root>
  ci-gates.sh install --src <dir> --dest <dir> --mode <claude|minimal|full|codex|overlays|gates|recommend>
  ci-gates.sh enumeration <root>
  ci-gates.sh size --config <file> <root>
  ci-gates.sh size-ratchet --base <ref> --config <file> <root>
  ci-gates.sh bench-size --config <file> <root>
  ci-gates.sh fragments [--config <file>] <dir>
  ci-gates.sh binaries <root>
  ci-gates.sh mustload --config <file> <root>
  ci-gates.sh tests-wired --allowlist <file> <root>
  ci-gates.sh rails [--audit] <root>
  ci-gates.sh guard-registry --registry <file> [--report [--days N]] <root>
EOF
}

# scan_files <path> — NUL-separated list of the files a repo scan may read.
# When <path> is a git work-tree root: `git ls-files -co --exclude-standard`
# (tracked + untracked-not-ignored), so nested worktrees and gitignored build
# dirs are never walked. Only outside a git root (a bare fixture dir, a tarball)
# does it fall back to `find`. A plain file argument is returned as-is.
scan_files() {
  local p="$1" top f
  # a symlink target is skipped like a symlink found under a directory (a dangling one would make grep exit 2)
  if [ ! -d "$p" ]; then [ -L "$p" ] || printf '%s\0' "$p"; return 0; fi
  if top="$(git -C "$p" rev-parse --show-toplevel 2>/dev/null)" \
    && [ "$(cd "$top" && pwd -P)" = "$(cd "$p" && pwd -P)" ]; then
    git -C "$p" ls-files -z -co --exclude-standard | while IFS= read -r -d '' f; do
      if [ -f "$p/$f" ] && [ ! -L "$p/$f" ]; then printf '%s\0' "$p/$f"; fi
    done
  else
    find "$p" -name .git -prune -o -type f -print0
  fi
}

# ---------------------------------------------------------------------------
# privacy — banned-term hygiene + secret detection.
#
# Fails closed unless the banlist exists AND holds at least one actionable
# (non-blank, non-comment) pattern; a comments-only or empty policy is treated
# as "no policy", not "nothing banned". Reports matching FILE NAMES only, never
# the matched content, so a real secret is never echoed into a log.
# ---------------------------------------------------------------------------
cmd_privacy() {
  local banlist=""
  local -a targets=()
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --banlist) banlist="${2:-}"; shift 2 ;;
      --banlist=*) banlist="${1#*=}"; shift ;;
      --) shift; while [ "$#" -gt 0 ]; do targets+=("$1"); shift; done ;;
      -*) die "privacy: unknown option: $1" ;;
      *) targets+=("$1"); shift ;;
    esac
  done

  [ -n "$banlist" ] || die "privacy: --banlist <file> is required (fail closed)"
  [ -f "$banlist" ] || die "privacy: banlist not found: $banlist (fail closed)"
  [ "${#targets[@]}" -gt 0 ] || die "privacy: at least one scan path is required (fail closed)"

  # The committed primary banlist supplies the baseline policy and must, as
  # before, hold at least one actionable (non-blank, non-comment) pattern.
  local -a patterns=() secret_pats=()
  collect_patterns "$banlist"
  [ "${#patterns[@]}" -gt 0 ] \
    || die "privacy: banlist has no actionable patterns (only blanks/comments): $banlist"

  local banlist_base
  banlist_base="$(basename "$banlist")"
  local -a skip_bases=( "$banlist_base" )

  # Optional sibling local override: insert '.local' before the primary's
  # extension (.banlist.txt -> .banlist.local.txt). Missing is normal; a present
  # sibling extends the committed policy for this run only. Its actionable
  # patterns join the scan set (an empty/comment-only sibling contributes
  # nothing), its EREs are validated on the same fail-closed, content-withheld
  # footing below, and its basename is excluded from the recursive scan so it
  # can never match itself.
  local banlist_local banlist_local_base
  banlist_local="${banlist%.*}.local.${banlist##*.}"
  if [ -f "$banlist_local" ]; then
    collect_patterns "$banlist_local"
    banlist_local_base="$(basename "$banlist_local")"
    skip_bases+=( "$banlist_local_base" )
  else
    # Fail closed in a linked worktree: gitignored files are not checked out there, so a missing local
    # banlist would silently skip identifier scans while the main checkout holds one.
    local gd gc main_local
    gd="$(git -C "$(dirname "$banlist")" rev-parse --absolute-git-dir 2>/dev/null)" || gd=""
    gc="$(git -C "$(dirname "$banlist")" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || gc=""
    main_local="$(dirname "$gc")/$(basename "$banlist_local")"
    if [ -n "$gd" ] && [ "$gd" != "$gc" ] && [ -f "$main_local" ]; then
      die "privacy: worktree lacks $(basename "$banlist_local") but the main checkout has it (fail closed); fix: cp '$main_local' '$banlist_local'"
    fi
  fi

  # Fail closed on a malformed policy: every actionable pattern must be a valid
  # ERE. Probe each against empty input BEFORE scanning so we can tell grep
  # exit 1 (valid pattern, simply no match) apart from exit 2 (invalid regex).
  local pat probe_status
  for pat in "${patterns[@]}"; do
    printf '' | grep -qE -e "$pat" 2>/dev/null && probe_status=0 || probe_status=$?
    [ "$probe_status" -le 1 ] \
      || die "privacy: a banlist pattern is not a valid ERE (content withheld); failing closed"
  done

  # Enumerate once (git ls-files in a repo root, see scan_files); the banlists
  # are skipped by basename so they can never match themselves.
  local -a scan=()
  local t f b skip sp
  for t in "${targets[@]}"; do
    while IFS= read -r -d '' f; do
      skip=0
      for b in "${skip_bases[@]}"; do [ "${f##*/}" = "$b" ] && skip=1; done
      # frozen synthetic leak/decoy corpora of the held-out secret benches (exact paths, no glob, and the sha256 pinned in secret-scan-allow.txt, so an edited file is scanned): fictional values by design, immutable once landed
      case "${f##*/}" in secret-leaks.txt|secret-decoys.txt)  # repo-relative path, so scanning a subdir still resolves it
        local d top; d="$(cd "$(dirname "$f")" && pwd -P)"; top="$(git -C "$d" rev-parse --show-toplevel 2>/dev/null)" || top=""
        case "${d#"$top"/}/${f##*/}" in docs/bench/security-gates-heldout-1024/secret-leaks.txt|docs/bench/security-gates-heldout-1024/secret-decoys.txt|docs/bench/security-gates-heldout2-1024/secret-leaks.txt|docs/bench/security-gates-heldout2-1024/secret-decoys.txt|docs/bench/security-gates-heldout3-1024/secret-leaks.txt|docs/bench/security-gates-heldout3-1024/secret-decoys.txt|docs/bench/secrets-heldout4-1025/secret-leaks.txt|docs/bench/secrets-heldout4-1025/secret-decoys.txt|docs/bench/secrets-heldout5-1025/secret-leaks.txt|docs/bench/secrets-heldout5-1025/secret-decoys.txt|docs/bench/secrets-heldout6-1025/secret-leaks.txt|docs/bench/secrets-heldout6-1025/secret-decoys.txt|docs/bench/secrets-heldout7-1025/secret-leaks.txt|docs/bench/secrets-heldout7-1025/secret-decoys.txt|docs/bench/secrets-heldout8-1025/secret-leaks.txt|docs/bench/secrets-heldout8-1025/secret-decoys.txt|docs/bench/secrets-heldout9-1025/secret-leaks.txt|docs/bench/secrets-heldout9-1025/secret-decoys.txt|docs/bench/secrets-heldout10-1025/secret-leaks.txt|docs/bench/secrets-heldout10-1025/secret-decoys.txt|docs/bench/secrets-heldout11-1025/secret-leaks.txt|docs/bench/secrets-heldout11-1025/secret-decoys.txt|docs/bench/secrets-heldout12-1025/secret-leaks.txt|docs/bench/secrets-heldout12-1025/secret-decoys.txt|docs/bench/secrets-heldout14-1026/secret-leaks.txt|docs/bench/secrets-heldout14-1026/secret-decoys.txt|docs/bench/secrets-heldout15-1026/secret-leaks.txt|docs/bench/secrets-heldout15-1026/secret-decoys.txt|docs/bench/secrets-heldout16-1026/secret-leaks.txt|docs/bench/secrets-heldout16-1026/secret-decoys.txt) [ -n "$top" ] && frozen_pinned "$f" "${d#"$top"/}/${f##*/}" && skip=1 ;; esac ;;
      esac
      [ "$skip" -eq 1 ] || scan+=("$f")
    done < <(scan_files "$t")
  done

  # Prefilter: ONE pass of `grep -f` over every pattern at once (same flags and 1000-file batches as the per-pattern greps below)
  # lists the only files any pattern can match, so a clean tree is read once, not once per pattern. Every pattern already passed
  # the ERE probe above, so the list holds only valid EREs. Same status rule as below: 0 = candidates, 1 = none, anything else
  # = gate error, which fails closed (a failed prefilter must never read as "no candidates"). The list is newline-delimited, so a
  # path holding a newline cannot round-trip (a hit would read as the clean files named after its pieces): such a tree skips the
  # prefilter and every file goes to the per-pattern scan below, as before.
  local i out cs nl_path=0
  local -a cand=()
  [ "${#scan[@]}" -eq 0 ] || case "${scan[*]}" in *$'\n'*) nl_path=1; cand=("${scan[@]}") ;; esac
  for ((i = 0; nl_path == 0 && i < ${#scan[@]}; i += 1000)); do
    out="$(grep -IlE -D skip -f <(printf '%s\n' "${patterns[@]}") -- "${scan[@]:i:1000}" 2>/dev/null)" && cs=0 || cs=$?
    case "$cs" in
      0) while IFS= read -r f; do cand+=("$f"); done <<<"$out" ;;
      1) : ;;
      *) die "privacy: grep failed while prefiltering (exit $cs); failing closed" ;;
    esac
  done

  local hit=0 files status
  [ "${#cand[@]}" -eq 0 ] || for pat in "${patterns[@]}"; do
    # -l: report file names only. -I: skip binaries. -D skip: never open a
    # FIFO/device (a stray named pipe blocks the scan forever). `--` guards dash-leading
    # target paths from being read as options. Capture grep's exit status
    # explicitly: 0 = matches, 1 = clean, anything else = gate error (no
    # always-success fallback, so a broken scan fails closed).
    # Chunked: one argv holding every path overflows ARG_MAX on large trees
    # (macOS fails at ~15K files with exit 126). Merge per-chunk statuses so a
    # match anywhere wins over clean and any error still fails closed.
    files="" status=1
    for ((i = 0; i < ${#cand[@]}; i += 1000)); do
      out="$(grep -IlE -D skip -e "$pat" -- "${cand[@]:i:1000}" 2>/dev/null)" && cs=0 || cs=$?
      case "$cs" in
        0) files+="${files:+$'\n'}$out"; [ "$status" -gt 1 ] || status=0 ;;
        1) : ;;
        *) status=$cs; break ;;
      esac
    done
    if [ "$status" -eq 0 ]; then
      for sp in ${secret_pats[@]+"${secret_pats[@]}"}; do
        [ "$sp" = "$pat" ] || continue
        files="$(printf '%s\n' "$files" | tr '\n' '\0' | xargs -0 python3 -I "$(dirname "${BASH_SOURCE[0]}")/secret_scan.py" --refilter "$pat")" \
          || die "privacy: secret_scan.py --refilter failed; failing closed"
        [ -n "$files" ] || status=1
      done
    fi
    case "$status" in
      0)
        printf 'BLOCK: a banned pattern matched (content withheld); files:\n' >&2
        printf '%s\n' "$files" | sed 's/^/  /' >&2
        hit=1 ;;
      1) : ;;  # clean: this pattern matched nothing
      *) die "privacy: grep failed while scanning (exit $status); failing closed" ;;
    esac
  done

  # Union with the gitleaks default rules (scripts/secret_scan.py): live-format secrets the banlist has no pattern for.
  # Fail closed: python3 missing or the scanner erroring blocks, never passes.
  if [ "${#scan[@]}" -gt 0 ]; then
    local sstatus=0 sout
    sout="$(printf '%s\0' "${scan[@]}" | xargs -0 -n 1000 -P "$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 8)" python3 -I "$(dirname "${BASH_SOURCE[0]}")/secret_scan.py")" || sstatus=$?
    if [ "$sstatus" -eq 0 ]; then :
    elif [ -n "$sout" ]; then printf 'BLOCK: a gitleaks rule matched (content withheld); files:\n%s\n' "$sout" >&2; hit=1
    else die "privacy: secret_scan.py failed (exit $sstatus); failing closed"
    fi
  fi

  [ "$hit" -eq 0 ] || die "privacy: banned pattern(s) present (see files above)"
  printf 'privacy: clean (%d pattern(s) + gitleaks rules scanned)\n' "${#patterns[@]}"
}

# ---------------------------------------------------------------------------
# routing — progressive disclosure integrity.
#
# Every references/*.md must be routed by basename from SKILL.md (or, when the
# skill has a references/full-map.md, from that map, which SKILL.md itself must
# name), and every route named in either file must resolve to a file. An
# oversized SKILL.md FAILS the gate against the documented byte budget, for every skill (no allowlist);
# broken routing always fails.
# ---------------------------------------------------------------------------
cmd_routing() {
  local max_bytes=""
  local -a dirs=()
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --max-bytes) max_bytes="${2:-}"; shift 2 ;;
      --max-bytes=*) max_bytes="${1#*=}"; shift ;;
      -*) die "routing: unknown option: $1" ;;
      *) dirs+=("$1"); shift ;;
    esac
  done

  [ "${#dirs[@]}" -eq 1 ] || die "routing: exactly one skill directory is required"
  local skill_dir="${dirs[0]}"
  local skill_md="$skill_dir/SKILL.md"
  [ -f "$skill_md" ] || die "routing: SKILL.md not found: $skill_md (fail closed)"

  local fail=0 f base p
  # A skill may route its references through references/full-map.md; the map
  # itself must then be routed from SKILL.md (checked by the loop below).
  local -a route_srcs=("$skill_md")
  if [ -f "$skill_dir/references/full-map.md" ]; then route_srcs+=("$skill_dir/references/full-map.md"); fi
  # 1) Every reference file is routed from SKILL.md (or from full-map.md).
  if [ -d "$skill_dir/references" ]; then
    for f in "$skill_dir"/references/*.md; do
      [ -e "$f" ] || continue   # nullglob-safe: skip the literal when no matches
      base="$(basename "$f")"
      # Fixed-string (-F) so a literal '.' in the basename matches only a dot;
      # a regex match would let 'literal.md' spuriously match 'literalXmd'.
      # full-map.md never counts as routing itself: SKILL.md must name it.
      if [ "$base" = full-map.md ]; then
        grep -qF -e "$base" -- "$skill_md" && continue
      elif grep -qF -e "$base" -- "${route_srcs[@]}"; then
        continue
      fi
      printf 'UNROUTED: references/%s\n' "$base" >&2
      fail=1
    done
  fi

  # 2) Every route named in SKILL.md (and full-map.md) resolves to a file.
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    if [ ! -f "$skill_dir/$p" ]; then
      printf 'DANGLING ROUTE: %s\n' "$p" >&2
      fail=1
    fi
  done < <(grep -ohE 'references/[A-Za-z0-9._-]+\.md' "${route_srcs[@]}" | sort -u)

  # 3) Size budget — FAILS on bloat (the ratchet has teeth) for every skill, with
  #    no per-skill allowlist: an oversized SKILL.md moves depth into a routed
  #    references/ file instead of earning an exemption.
  if [ -n "$max_bytes" ]; then
    local size
    size="$(wc -c < "$skill_md" | tr -d '[:space:]')"
    if [ "$size" -gt "$max_bytes" ]; then
      printf 'SIZE FAIL: %s SKILL.md is %s bytes (exceeds %s-byte budget)\n' \
        "$(basename "$skill_dir")" "$size" "$max_bytes" >&2
      fail=1
    fi
  fi

  [ "$fail" -eq 0 ] || die "routing: unrouted and/or dangling references present"
  printf 'routing: ok\n'
}

# ---------------------------------------------------------------------------
# version — VERSION is byte-exact ASCII core semver; first CHANGELOG heading announces it.
#
# Accepts a flat fixture root (<root>/VERSION) or the real repo, where VERSION
# lives nested in the skill and CHANGELOG.md sits at the repo root.
# ---------------------------------------------------------------------------
cmd_version() {
  local -a roots=()
  while [ "$#" -gt 0 ]; do
    case "$1" in
      -*) die "version: unknown option: $1" ;;
      *) roots+=("$1"); shift ;;
    esac
  done
  [ "${#roots[@]}" -eq 1 ] || die "version: exactly one root directory is required"
  local root="${roots[0]}"

  # Prefer the real nested skill VERSION; fall back to a flat fixture root.
  local version_file=""
  if [ -f "$root/.claude/skills/deep-code-review/VERSION" ]; then
    version_file="$root/.claude/skills/deep-code-review/VERSION"
  elif [ -f "$root/VERSION" ]; then
    version_file="$root/VERSION"
  else
    die "version: no VERSION file found under $root (fail closed)"
  fi

  local changelog="$root/CHANGELOG.md"
  [ -f "$changelog" ] || die "version: no CHANGELOG.md under $root (fail closed)"

  # Validate raw bytes before converting them to a shell string. Bash command
  # substitution cannot carry NUL; the hexadecimal representation can. This
  # permits only ASCII core SemVer with no leading zero in any multi-digit part,
  # plus one optional terminal LF. No normalization is performed.
  local version_hex
  version_hex="$(LC_ALL=C od -An -v -tx1 "$version_file" | tr -d '[:space:]')"
  [[ "$version_hex" =~ ^(30|3[1-9](3[0-9])*)2e(30|3[1-9](3[0-9])*)2e(30|3[1-9](3[0-9])*)(0a)?$ ]] \
    || die "version: VERSION must be byte-exact ASCII core semver with optional final LF"

  # Safe only after raw-byte validation above: the input cannot contain NUL,
  # whitespace except an optional terminal LF, or more than one line.
  local ver
  ver="$(LC_ALL=C tr -d '\n' < "$version_file")"
  printf 'VERSION=%s (from %s)\n' "$ver" "$version_file"

  # The current release must be the first release heading. Searching later
  # headings would allow stale changelog ordering to pass provenance checks.
  local first_heading
  first_heading="$(LC_ALL=C grep -m1 '^## ' "$changelog" || true)"
  [ -n "$first_heading" ] || die "version: CHANGELOG has no release heading"
  case "$first_heading" in
    "## $ver"|"## $ver "*|"## [$ver]"|"## [$ver] "*) ;;
    *) die "version: first CHANGELOG release heading does not announce $ver" ;;
  esac

  # The plugin manifest must carry the same version (land-release.sh stamps it); the marketplace entry
  # must carry none, because plugin.json silently wins when both are set.
  local pj="$root/.claude-plugin/plugin.json" mj="$root/.claude-plugin/marketplace.json"
  local hm
  for hm in "$pj" "$root/.codex-plugin/plugin.json" "$root/gemini-extension.json"; do
    [ -f "$hm" ] || continue
    [ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("version",""))' "$hm" 2>/dev/null)" = "$ver" ] \
      || die "version: ${hm#"$root"/} version does not equal $ver"
  done
  if [ -f "$mj" ] && grep -q '"version"' "$mj"; then
    die "version: marketplace.json must not set a version (plugin.json is the single source)"
  fi

  printf 'version: ok (%s announced in CHANGELOG)\n' "$ver"
}

# ---------------------------------------------------------------------------
# install — drive the real installer and verify what it vendored.
#
# Calls the repo's own install.sh (never a reimplementation), then checks that
# the docs the skill cites were copied in as their REAL content, not left as a
# preexisting placeholder. Fails closed if either docs source or installed copy
# is missing or mismatched.
# ---------------------------------------------------------------------------
cmd_install() {
  local src="" dest="" mode=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --src) src="${2:-}"; shift 2 ;;
      --src=*) src="${1#*=}"; shift ;;
      --dest) dest="${2:-}"; shift 2 ;;
      --dest=*) dest="${1#*=}"; shift ;;
      --mode) mode="${2:-}"; shift 2 ;;
      --mode=*) mode="${1#*=}"; shift ;;
      -*) die "install: unknown option: $1" ;;
      *) die "install: unexpected argument: $1" ;;
    esac
  done

  [ -n "$src" ]  || die "install: --src <dir> is required"
  [ -n "$dest" ] || die "install: --dest <dir> is required"
  [ -n "$mode" ] || die "install: --mode <claude|minimal|full|codex|overlays|gates|recommend> is required"
  [ -d "$src" ]  || die "install: --src not found: $src"
  [ -d "$dest" ] || die "install: --dest not found: $dest"

  local installer="$src/install.sh"
  [ -f "$installer" ] || die "install: real installer not found: $installer"

  local -a mode_flags=()
  case "$mode" in
    claude)       mode_flags=(--claude-only) ;;
    minimal)      mode_flags=(--minimal) ;;
    codex)        mode_flags=(--with-codex) ;;   # multi-path plus codex adapter
    full|default) : ;;   # agent-agnostic multi-path default (review only)
    overlays)     mode_flags=(--full) ;;         # review + delivery + critic
    gates)        mode_flags=(--claude-only --with-gates) ;;  # CI-gates wiring, review-only host
    recommend)    mode_flags=(--recommend) ;;    # inspect only; no writes
    *) die "install: unsupported mode: $mode (want claude|minimal|full|codex|overlays|gates|recommend)" ;;
  esac

  # Run the REAL installer; set -e preserves its exit code (no || true).
  bash "$installer" ${mode_flags[@]+"${mode_flags[@]}"} "$dest"

  if [ "$mode" = "recommend" ]; then
    # Recommend must not create skill trees or AGENTS.md.
    if [ -e "$dest/.claude" ] || [ -e "$dest/AGENTS.md" ]; then
      die "install: --recommend wrote to the destination (must be read-only)"
    fi
    printf 'install: ok (recommend mode; no writes)\n'
    return 0
  fi

  # Postcondition: the installer vendors the repo's docs into the installed
  # skill's references/, and the result is the real content (not a placeholder).
  local skill_rel=".claude/skills/deep-code-review"
  local -a pairs=(
    "docs/standards-index.md:${skill_rel}/references/standards-index.md"
    "docs/example-review-report.md:${skill_rel}/references/example-review-report.md"
  )
  local pair srcdoc inst
  for pair in "${pairs[@]}"; do
    srcdoc="$src/${pair%%:*}"
    inst="$dest/${pair##*:}"
    [ -f "$srcdoc" ] || die "install: docs source missing in --src: $srcdoc"
    [ -f "$inst" ]   || die "install: installed reference missing: $inst"
    ! grep -q 'PLACEHOLDER' "$inst" \
      || die "install: installed reference is still a placeholder: $inst"
    cmp -s "$inst" "$srcdoc" \
      || die "install: installed reference does not equal docs source: $inst"
  done

  if [ "$mode" = "overlays" ]; then
    [ -f "$dest/.claude/skills/agentic-delivery/SKILL.md" ] \
      || die "install: overlays mode missing agentic-delivery"
    [ -f "$dest/.claude/skills/idea-critic/SKILL.md" ] \
      || die "install: overlays mode missing idea-critic"
  else
    # Default review-only modes must not dump overlays.
    if [ -e "$dest/.claude/skills/agentic-delivery" ] \
      || [ -e "$dest/.claude/skills/idea-critic" ]; then
      die "install: review-only mode installed an overlay skill"
    fi
  fi

  printf 'install: ok (%s mode; docs vendored and verified)\n' "$mode"
}

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# enumeration — every shipped skill is present in every hand-maintained list.
#
# Catches the drift class that shipped despite green CI: a new skill missing from
# agentic-ceo's registry (unroutable), from install.sh (uninstallable), from the
# ci.yml routing lines (ungated), from the checksum find-list (unpinned), or from
# recommend-overlays.py (mis-classified). These lists are hand-enumerated, so the
# globbed self-tests cannot see a gap. Fail closed. Directional: it catches a skill
# on disk that is missing from a list, not a stale list entry for a deleted skill.
# ---------------------------------------------------------------------------
cmd_enumeration() {
  local root="."
  while [ "$#" -gt 0 ]; do
    case "$1" in
      -*) die "enumeration: unknown option: $1" ;;
      *) root="$1"; shift ;;
    esac
  done
  local skills_dir="$root/.claude/skills"
  [ -d "$skills_dir" ] || die "enumeration: no skills dir at $skills_dir (fail closed)"
  local ci="$root/.github/workflows/ci.yml"
  local checksums="$root/scripts/write-checksums.sh"
  local installer="$root/install.sh"
  local registry="$skills_dir/agentic-ceo/SKILL.md"
  local recommend="$root/scripts/recommend-overlays.py"
  local f
  for f in "$ci" "$checksums" "$installer" "$registry" "$recommend"; do
    [ -f "$f" ] || die "enumeration: missing required file: $f (fail closed)"
  done

  local bt='`'
  local fail=0 d name sver fmver fmline has_skill has_ver vname
  # check #7 allowlist: the skills whose SKILL.md enumerates EVERY eval id.
  local verif_enum="business-ops contribution growth-analytics positioning product-discovery product-output-safety"
  for d in "$skills_dir"/*/; do
    [ -d "$d" ] || continue
    name="$(basename "$d")"
    # 1) ci.yml routing INVOCATION (per-skill line, or the glob loop below). Anchored to
    #    the `ci-gates.sh routing` call so a bare mention (a comment) cannot satisfy it.
    #    A glob loop (`for d in .claude/skills/*/` calling `routing ... "$d"`) covers every
    #    skill, so adding one edits no shared list.
    grep -qE "ci-gates\.sh routing .*\.claude/skills/${name}[[:space:]]*\$" "$ci" \
      || { grep -qE '^[[:space:]]*for [a-z_]+ in \.claude/skills/\*/; do' "$ci" && grep -qE '^[[:space:]]*[^#[:space:]].*ci-gates\.sh routing .*"\$d"' "$ci"; } \
      || { printf 'ENUM: %s has no ci.yml routing line\n' "$name" >&2; fail=1; }
    # 2) write-checksums.sh find-list (else the skill tree is unpinned). The path
    #    followed by whitespace matches the `find` argument list; write-checksums.sh
    #    holds no other skill paths, so a bare-mention false-PASS has no vector here.
    #    Or the glob `find .claude/skills/*/` (a non-comment line), which pins every skill dir.
    grep -qE "\.claude/skills/${name}[[:space:]]" "$checksums" \
      || grep -qE '^[[:space:]]*find \.claude/skills/\*/' "$checksums" \
      || { printf 'ENUM: %s absent from write-checksums.sh find-list\n' "$name" >&2; fail=1; }
    # 3) install.sh — the base ships always; every overlay needs a SKILLS+= line
    if [ "$name" != "deep-code-review" ]; then
      grep -qF "SKILLS+=(\"${name}\")" "$installer" \
        || { printf 'ENUM: %s has no install.sh SKILLS+= line\n' "$name" >&2; fail=1; }
    fi
    # 4) agentic-ceo registry — a table ROW (^| `name` |...), not merely prose. Tolerates
    #    any cell padding before the closing pipe so a table reformat is not a false FAIL.
    if [ "$name" != "agentic-ceo" ]; then
      grep -qE "^\| ${bt}${name}${bt}[[:space:]]*\|" "$registry" \
        || { printf 'ENUM: %s has no agentic-ceo registry row\n' "$name" >&2; fail=1; }
    fi
    # 5) recommend-overlays.py knows the skill (else it mis-classifies at --recommend).
    #    Quoted set-literal form so a name is not a substring false-match ("critic" is
    #    not a substring of "idea-critic").
    grep -qF "\"${name}\"" "$recommend" \
      || { printf 'ENUM: %s not named in recommend-overlays.py\n' "$name" >&2; fail=1; }
    # 6) A skill dir must carry BOTH a SKILL.md and a VERSION, and the SKILL.md
    #    frontmatter metadata.version must equal that VERSION. Fail closed: nothing
    #    reads the stamp at runtime, so without this check a drift — or a missing
    #    VERSION — is invisible to every other gate (the stamp slid on the lockstep
    #    skills for seven releases, v1.101.0–v1.107.0, before it existed). The stamp
    #    is read as metadata.version — the version: key inside the frontmatter
    #    metadata: block — so neither a body line nor a description block-scalar
    #    version: can satisfy it. A dir under skills/ with NEITHER file is a
    #    malformed (half-added or stray) skill dir — a *fully-enumerated* one still
    #    passes checks 1–5, so check #6 fails it closed here rather than relying on a
    #    separate CI step (the globbed name-matches-dir job and `routing`).
    has_skill=0; has_ver=0
    if [ -f "$d/SKILL.md" ]; then has_skill=1; fi
    if [ -f "$d/VERSION" ]; then has_ver=1; fi
    if [ "$has_skill" = 0 ] && [ "$has_ver" = 0 ]; then
      printf 'ENUM: %s has neither SKILL.md nor VERSION (fail closed)\n' "$name" >&2; fail=1
    elif [ "$has_skill" = 1 ] && [ "$has_ver" = 0 ]; then
      printf 'ENUM: %s has a SKILL.md but no VERSION (fail closed)\n' "$name" >&2; fail=1
    elif [ "$has_ver" = 1 ] && [ "$has_skill" = 0 ]; then
      printf 'ENUM: %s has a VERSION but no SKILL.md (fail closed)\n' "$name" >&2; fail=1
    elif [ "$has_skill" = 1 ] && [ "$has_ver" = 1 ]; then
      sver="$(LC_ALL=C tr -d '\n' < "$d/VERSION")"
      # Extract metadata.version, anchored to the metadata: block. `|| true`: no
      # match yields grep exit 1, which would abort under `set -o pipefail`; the
      # empty result is the signal the absent/unparseable branches act on.
      # Match version: only as a DIRECT child of metadata: (the repo's 2-space
      # convention, verified across all skills). A deeper-nested `sub:\n    version:`
      # is skipped, so a nested decoy cannot mask a drift of the real stamp; a skill
      # that deviates from 2-space reads as "no stamp" and fails closed.
      fmline="$(awk '
        /^---[[:space:]]*$/ {c++; next}
        c!=1 {next}
        /^metadata:[[:space:]]*$/ {inmeta=1; next}
        /^[^[:space:]]/ {inmeta=0}
        inmeta && /^  version:[[:space:]]/ {print; exit}
      ' "$d/SKILL.md" || true)"
      fmver="$(printf '%s' "$fmline" | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)"
      if [ -z "$fmline" ]; then
        printf 'ENUM: %s SKILL.md has no metadata.version stamp\n' "$name" >&2; fail=1
      elif [ -z "$fmver" ]; then
        printf 'ENUM: %s SKILL.md metadata.version is unparseable (%s)\n' "$name" "$(printf '%s' "$fmline" | tr -s '[:space:]' ' ')" >&2; fail=1
      elif [ "$fmver" != "$sver" ]; then
        printf 'ENUM: %s SKILL.md frontmatter version (%s) != VERSION (%s)\n' "$name" "$fmver" "$sver" >&2; fail=1
      fi
    fi
    # 7) Verification-list completeness — a skill that enumerates EVERY eval id in
    #    its SKILL.md (one bullet per eval, ids in backticks, closed by "plants these
    #    cases") must name every id in evals/evals.json, so a later-added eval cannot
    #    leave its Verification bullet forgotten. Matches the backticked `id` so a bare
    #    substring elsewhere in the prose cannot satisfy it. CLOSED, MANUAL allowlist
    #    (`verif_enum`): the "plants" marker is ambiguous — idea-critic and agentic-ceo
    #    carry it but name only KEY cases, and the large skills (deep-code-review,
    #    agentic-delivery) do not enumerate, so an unscoped check would false-flag them
    #    (already-litigated). UNLIKE checks 1–5, this list does NOT self-gate: a new
    #    enumerate-every-id skill left off it is silently uncovered (fail-open on the
    #    ADDITION), so it must be added by hand. The resolves-check after the loop
    #    fail-closes a typo'd/stale entry, but cannot catch a missing addition. This
    #    doc-sync class surfaced FOUR times before this gate — product-output-safety
    #    (eval added v1.75.0, bullet forgotten until this wave found it), v1.125.0, and
    #    two caught in review at v1.133.0 — with nothing referencing eval ids.
    case " $verif_enum " in
      *" $name "*)
        if [ -f "$d/evals/evals.json" ]; then
          while IFS= read -r eid; do
            [ -n "$eid" ] || continue
            grep -qF -- "${bt}${eid}${bt}" "$d/SKILL.md" \
              || { printf 'ENUM: %s eval id "%s" is missing from its SKILL.md Verification list (doc-sync)\n' "$name" "$eid" >&2; fail=1; }
          done < <(grep -oE '"id"[[:space:]]*:[[:space:]]*"[^"]+"' "$d/evals/evals.json" | sed -E 's/.*"([^"]+)"$/\1/' || true)
        else
          printf 'ENUM: %s is Verification-enumerated but has no evals/evals.json (fail closed)\n' "$name" >&2; fail=1
        fi
        ;;
    esac
  done

  # check-#7 allowlist drift: on the real suite (guarded by the base skill's presence,
  # so a minimal test fixture that legitimately omits these overlays is skipped), every
  # name in verif_enum must resolve to a skill dir — else a typo or a post-rename stale
  # entry silently disables the check (fail-open on a fail-closed gate; the exact
  # hand-list drift cmd_enumeration exists to catch).
  if [ -d "$skills_dir/deep-code-review" ]; then
    for vname in $verif_enum; do
      [ -d "$skills_dir/$vname" ] \
        || { printf 'ENUM: check-#7 allowlist names "%s", not a skill dir (typo or stale — fix verif_enum)\n' "$vname" >&2; fail=1; }
    done
  fi

  [ "$fail" -eq 0 ] || die "enumeration: one or more skills are not fully enumerated"
  printf 'enumeration: ok\n'
}

# ---------------------------------------------------------------------------
# size — frozen byte-count budgets for shipped skill docs (dogfoods this
# repo's own skill-authoring-and-size.md: "A documented budget, enforced").
#
# Measured in BYTES (`wc -c`), not lines: a line-count budget can be beaten by
# packing more prose onto fewer, longer lines — the file gets bigger (more
# context tokens paid on load) while its line count goes down or holds still.
# Bytes track the actual on-load cost skill-authoring-and-size.md is pricing.
#
# POLICY = FREEZE-RATCHET: scripts/size-budgets.tsv pins each file's budget at
# its size when adopted; a budget only ever moves down (consolidation), never
# up (see cmd_size_ratchet below for the CI-checkable version of that rule).
# Fails closed in BOTH directions: a shipped SKILL.md/references/*.md with
# no row in the config is a failure (forces a new file to declare a budget,
# mirroring cmd_routing's "every reference is routed"), and a config row whose
# file no longer exists is also a failure (a stale entry cannot silently mask
# a rename/delete). Plain indexed arrays only (no `declare -A`): the repo's own
# local bash is 3.2, which has no associative arrays.
# ---------------------------------------------------------------------------
cmd_size() {
  local config="" root=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --config) config="${2:-}"; shift 2 ;;
      --config=*) config="${1#*=}"; shift ;;
      -*) die "size: unknown option: $1" ;;
      *) [ -z "$root" ] || die "size: unexpected extra argument: $1"; root="$1"; shift ;;
    esac
  done
  [ -n "$config" ] || die "size: --config <file> is required (fail closed)"
  [ -f "$config" ] || die "size: config not found: $config (fail closed)"
  [ -n "$root" ] || die "size: <root> directory is required (fail closed)"
  [ -d "$root" ] || die "size: root not found: $root (fail closed)"
  # The unit declaration is mandatory: without it size-ratchet would read the
  # config as pre-byte-adoption and skip, so deleting the line (then re-adding
  # it alongside a raise) would bypass the ratchet. Fail closed when absent.
  grep -q '^# unit: bytes$' "$config" \
    || die "size: config lacks the required '# unit: bytes' line: $config (fail closed)"

  # Parse actionable rows (path<TAB>budget); blank/comment lines are skipped.
  # Plain parallel arrays, aligned by index — portable to bash 3.2.
  local -a cfg_paths=() cfg_budgets=()
  local _line _trimmed _path _budget
  while IFS= read -r _line || [ -n "$_line" ]; do
    _trimmed="${_line#"${_line%%[![:space:]]*}"}"   # strip leading whitespace
    case "$_trimmed" in
      ''|'#'*) continue ;;
    esac
    _path="${_trimmed%%$'\t'*}"
    [ "$_path" != "$_trimmed" ] \
      || die "size: malformed row (no TAB separator) in $config: $_trimmed"
    _budget="${_trimmed#*$'\t'}"
    case "$_budget" in
      ''|*[!0-9]*) die "size: malformed budget \"$_budget\" for $_path in $config (fail closed)" ;;
    esac
    cfg_paths+=("$_path")
    cfg_budgets+=("$_budget")
  done < "$config"

  [ "${#cfg_paths[@]}" -gt 0 ] \
    || die "size: config has no actionable rows (only blanks/comments): $config"

  local fail=0 f rel i found budget bytes
  # 1) Every shipped SKILL.md / references/*.md on disk must have a budget row.
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    rel="${f#"$root"/}"
    found=0
    for i in "${!cfg_paths[@]}"; do
      if [ "${cfg_paths[$i]}" = "$rel" ]; then found=1; break; fi
    done
    if [ "$found" -eq 0 ]; then
      printf 'SIZE MISSING BUDGET: %s has no row in %s (fail closed)\n' "$rel" "$config" >&2
      fail=1
    fi
  done < <(scan_files "$root" | tr '\0' '\n' | grep -E '/\.claude/skills/(.*/)?(SKILL\.md|references/[^/]*\.md)$' | LC_ALL=C sort)

  # 2) Every budget row must resolve to a real file and stay within budget.
  for i in "${!cfg_paths[@]}"; do
    rel="${cfg_paths[$i]}"
    budget="${cfg_budgets[$i]}"
    f="$root/$rel"
    if [ ! -f "$f" ]; then
      printf 'SIZE DANGLING: %s in %s does not exist on disk (fail closed)\n' "$rel" "$config" >&2
      fail=1
      continue
    fi
    bytes="$(LC_ALL=C wc -c < "$f" | tr -d '[:space:]')"
    if [ "$bytes" -gt "$budget" ]; then
      printf 'SIZE FAIL: %s is %s bytes (budget %s) — consolidate; budgets ratchet down, never up\n' \
        "$rel" "$bytes" "$budget" >&2
      fail=1
    fi
    # Core cap: consumers cap each skill core at ~4,000 tokens (chars/4), so every
    # SKILL.md must be <=16000 bytes. Allowlist = the one core still over it (deep-code-review) when
    # the cap was adopted; its row budget above freezes it (may shrink, never grow).
    case "$rel" in
      */SKILL.md)
        case "$rel" in
          .claude/skills/deep-code-review/SKILL.md) ;;
          *) if [ "$bytes" -gt 16000 ]; then
               printf 'SIZE FAIL: %s is %s bytes (core cap 16000) — move depth into a routed references/ file\n' \
                 "$rel" "$bytes" >&2
               fail=1
             fi ;;
        esac ;;
    esac
  done

  [ "$fail" -eq 0 ] \
    || die "size: one or more files exceed their frozen budget, or are un-budgeted/dangling"
  printf 'size: ok (%d file(s) within budget)\n' "${#cfg_paths[@]}"
}

# ---------------------------------------------------------------------------
# size-ratchet — CI-checkable enforcement of cmd_size's freeze-ratchet POLICY:
# no row in a byte-budget config (e.g. scripts/size-budgets.tsv) may increase
# versus a base ref's copy of that same config, unless a commit message in
# <base>..HEAD, or a CHANGELOG.md line ADDED since <base> (and absent from the
# base's CHANGELOG.md), carries an explicit marker line naming the exact raise:
#
#   size-budget-raise: <path> <old-bytes>→<new-bytes> <reason>
#
# <old-bytes> is the larger of the file's size at <base> and its row there (an
# unlanded base's rows are stale because lanes do not commit them; a hand-kept
# row above the size is a budget).
#
# A marker already in the base's CHANGELOG.md never approves a new raise: only
# lines the change itself adds count. Wired into ci.yml ("Size budgets ratchet
# down") against the PR base / push before-SHA; run locally as:
#
#   bash scripts/ci-gates.sh size-ratchet --base <ref> \
#     --config scripts/size-budgets.tsv .
#
# The working-tree config must declare `# unit: bytes` (fail closed, like
# cmd_size). The one skip: a base config WITHOUT that line predates byte
# adoption (its rows are line counts), so rows are not comparable. cmd_size
# requires the line, so after adoption a base without it cannot exist.
#
# Fails closed: an unresolvable --base (bad ref, shallow clone missing the
# commit, not a git repo) is a hard failure, never a silent skip. A config
# row that is new at HEAD (absent from the base ref's copy) has nothing to
# ratchet against and is not a violation. A row present in both that shrank
# or held steady is never a violation. Only a row present in both whose
# budget is strictly greater at HEAD than at the base ref requires the
# marker. Plain indexed arrays only (no `declare -A`/`local -n`): the repo's
# own local bash is 3.2, which has neither associative arrays nor namerefs —
# so the base-ref and working-tree configs are parsed with two separate
# inline loops into their own arrays, mirroring cmd_size's style.
#
# Silent row deletion is caught too: a row present at base but absent at HEAD
# is only legitimate when the file it names is actually gone from the working
# tree (a real deletion, nothing to budget any more). If the file still
# exists on disk, dropping its row would let it grow unbounded and unbudgeted
# forever without a single ratchet failure — so a row that just vanishes
# while its file survives is a hard fail, no marker can approve it (this
# isn't a raise, there is nothing to document). Covers hand-kept rows outside
# `cmd_size`'s `.claude/skills` glob (e.g. `README.md`), not only auto-scanned
# ones.
# ---------------------------------------------------------------------------
cmd_size_ratchet() {
  local base="" config="" root=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --base) base="${2:-}"; shift 2 ;;
      --base=*) base="${1#*=}"; shift ;;
      --config) config="${2:-}"; shift 2 ;;
      --config=*) config="${1#*=}"; shift ;;
      -*) die "size-ratchet: unknown option: $1" ;;
      *) [ -z "$root" ] || die "size-ratchet: unexpected extra argument: $1"; root="$1"; shift ;;
    esac
  done
  [ -n "$base" ] || die "size-ratchet: --base <ref> is required (fail closed)"
  [ -n "$config" ] || die "size-ratchet: --config <file> is required (fail closed)"
  [ -f "$config" ] || die "size-ratchet: config not found: $config (fail closed)"
  [ -n "$root" ] || die "size-ratchet: <root> directory is required (fail closed)"
  [ -d "$root" ] || die "size-ratchet: root not found: $root (fail closed)"

  git -C "$root" rev-parse --git-dir >/dev/null 2>&1 \
    || die "size-ratchet: $root is not a git repository (fail closed)"
  git -C "$root" rev-parse --verify --quiet "${base}^{commit}" >/dev/null \
    || die "size-ratchet: base ref \"$base\" does not resolve to a commit (fail closed; unresolvable base)"

  # Resolve config's path relative to the repo top level, so it can be looked
  # up inside the base ref's tree via `git show <base>:<relpath>`.
  local config_abs root_abs relconfig
  config_abs="$(cd "$(dirname "$config")" && pwd)/$(basename "$config")" \
    || die "size-ratchet: cannot resolve config path: $config"
  root_abs="$(cd "$root" && pwd)" || die "size-ratchet: cannot resolve root path: $root"
  case "$config_abs" in
    "$root_abs"/*) relconfig="${config_abs#"$root_abs"/}" ;;
    *) die "size-ratchet: config ($config) must live under root ($root)" ;;
  esac

  # Parse the current (working-tree) config — same row grammar as cmd_size.
  local -a new_paths=() new_budgets=()
  local _line _trimmed _path _budget
  while IFS= read -r _line || [ -n "$_line" ]; do
    _trimmed="${_line#"${_line%%[![:space:]]*}"}"
    case "$_trimmed" in
      ''|'#'*) continue ;;
    esac
    _path="${_trimmed%%$'\t'*}"
    [ "$_path" != "$_trimmed" ] \
      || die "size-ratchet: malformed row (no TAB separator) in $config: $_trimmed"
    _budget="${_trimmed#*$'\t'}"
    case "$_budget" in
      ''|*[!0-9]*) die "size-ratchet: malformed budget \"$_budget\" for $_path in $config (fail closed)" ;;
    esac
    new_paths+=("$_path")
    new_budgets+=("$_budget")
  done < "$config"
  [ "${#new_paths[@]}" -gt 0 ] \
    || die "size-ratchet: config has no actionable rows (only blanks/comments): $config"
  grep -q '^# unit: bytes$' "$config" \
    || die "size-ratchet: config lacks the required '# unit: bytes' line: $config (fail closed)"

  # Parse the base ref's copy of the same config, if it existed there. A
  # config absent at base (new file since then) means every current row is
  # new — nothing to ratchet against, not a failure.
  local -a old_paths=() old_budgets=()
  local old_content
  if old_content="$(git -C "$root" show "${base}:${relconfig}" 2>/dev/null)"; then
    # Base predates byte adoption (its budgets are line counts): rows are not
    # comparable across units, so the adoption commit cannot ratchet — say so,
    # pass. Only the BASE is consulted; the working tree must carry the line.
    if ! grep -q '^# unit: bytes$' <<<"$old_content"; then
      printf 'size-ratchet: base %s budgets use a different unit (pre-byte adoption) -- not comparable, skipped\n' "$base"
      return 0
    fi
    while IFS= read -r _line || [ -n "$_line" ]; do
      _trimmed="${_line#"${_line%%[![:space:]]*}"}"
      case "$_trimmed" in
        ''|'#'*) continue ;;
      esac
      _path="${_trimmed%%$'\t'*}"
      [ "$_path" != "$_trimmed" ] || continue
      _budget="${_trimmed#*$'\t'}"
      case "$_budget" in
        ''|*[!0-9]*) continue ;;
      esac
      old_paths+=("$_path")
      old_budgets+=("$_budget")
    done <<<"$old_content"
  fi

  # Marker sources, computed once: commit messages in range, and only the
  # CHANGELOG.md / changelog.d fragment lines added since base (working tree vs base, so a local
  # pre-commit run sees the same thing CI sees on a clean checkout). A line
  # that already exists in the base's CHANGELOG.md is dropped, so moving or
  # re-adding an old marker cannot approve a new raise.
  local range_msgs added_log base_log
  range_msgs="$(git -C "$root" log --format=%B "${base}..HEAD" 2>/dev/null)" \
    || die "size-ratchet: cannot read commit messages in ${base}..HEAD (fail closed)"
  base_log="$(git -C "$root" show "${base}:CHANGELOG.md" 2>/dev/null || true)"
  added_log="$(git -C "$root" diff --no-color --no-ext-diff -U0 "$base" -- CHANGELOG.md changelog.d 2>/dev/null \
    | grep -E '^\+' | grep -vE '^\+\+\+ ' | sed 's/^+//' || true)"

  local fail=0 i j p new_b old_b found marker base_sz msum n
  for i in "${!new_paths[@]}"; do
    p="${new_paths[$i]}"
    new_b="${new_budgets[$i]}"
    found=0
    old_b=""
    for j in "${!old_paths[@]}"; do
      if [ "${old_paths[$j]}" = "$p" ]; then found=1; old_b="${old_budgets[$j]}"; break; fi
    done
    [ "$found" -eq 1 ] || continue
    # Rows are rebuilt at land time (regen-unlanded.sh), so a base from an unlanded wave carries stale rows:
    # the raise is measured from the larger of the base row and the file's real size at base (a hand-kept
    # row above the size is a budget and stays one).
    base_sz="$(git -C "$root" cat-file -s "${base}:${p}" 2>/dev/null)" && [ "$base_sz" -gt "$old_b" ] && old_b="$base_sz"
    [ "$new_b" -gt "$old_b" ] || continue
    # Only the files scripts/skill_index.py generates (.claude/skills/INDEX.md, <skill>/INDEX.md,
    # <skill>/INDEX-scripts.md; exact depth) are exempt: they derive from reference files that are
    # themselves ratcheted and are regenerated by CI, so their budget row may rise freely. Hand-written
    # INDEX.md files elsewhere (e.g. docs/INDEX.md) still need a raise line.
    [[ "$p" =~ ^\.claude/skills/(INDEX|[^/]+/INDEX(-scripts)?)\.md$ ]] && continue

    marker="size-budget-raise: $p ${old_b}→${new_b}"
    # Several changes merged into one union each raise the same row from the same old value, so no single marker
    # names the sum: accept when the markers sharing <path> and <old> add up (new-old) exactly.
    msum=0
    for n in $( { printf '%s\n' "$range_msgs"; printf '%s\n' "$added_log"; } \
        | grep -F -- "size-budget-raise: $p ${old_b}→" | sed -n "s/.*${old_b}→\([0-9][0-9]*\).*/\1/p" | sort -u); do
      # a marker only in the base's CHANGELOG (re-worded or re-added) never counts, as above
      grep -qF -- "size-budget-raise: $p ${old_b}→${n}" <<<"$range_msgs" \
        || ! grep -qF -- "size-budget-raise: $p ${old_b}→${n}" <<<"$base_log" || continue
      [ "$n" -gt "$old_b" ] && msum=$((msum + n - old_b))
    done
    # here-strings, not `printf | grep -q`: under pipefail grep -q's early exit SIGPIPEs printf (141) on a big log
    if grep -qF -- "$marker" <<<"$range_msgs" \
       || { grep -qF -- "$marker" <<<"$added_log" \
            && ! grep -qF -- "$marker" <<<"$base_log"; } \
       || [ "$msum" -eq $((new_b - old_b)) ]; then
      printf 'size-ratchet: %s raised %s->%s with a documented marker (ok)\n' "$p" "$old_b" "$new_b"
    else
      printf 'RATCHET FAIL: %s raised %s->%s bytes with no "%s <reason>" line in the %s..HEAD commit range or among CHANGELOG.md / changelog.d lines added since base\n' \
        "$p" "$old_b" "$new_b" "$marker" "$base" >&2
      printf '  fix: paste into changelog.d/<slug>.md:  %s <reason>\n' "$marker" >&2
      fail=1
    fi
  done

  # A row present at base but missing at HEAD is only legitimate when its
  # file is actually gone from the working tree; if the file still exists,
  # the row was dropped silently and the gate must fail closed.
  for j in "${!old_paths[@]}"; do
    p="${old_paths[$j]}"
    found=0
    for i in "${!new_paths[@]}"; do
      if [ "${new_paths[$i]}" = "$p" ]; then found=1; break; fi
    done
    [ "$found" -eq 0 ] || continue
    if [ -f "$root/$p" ]; then
      printf 'RATCHET FAIL: %s had a budget row at %s with no row at HEAD, but the file still exists (silent row deletion; fail closed)\n' \
        "$p" "$base" >&2
      fail=1
    fi
  done

  [ "$fail" -eq 0 ] \
    || die "size-ratchet: one or more budget rows increased vs $base with no documented size-budget-raise marker, or a row was silently dropped for a file that still exists"
  printf 'size-ratchet: ok (no undocumented budget increases vs %s)\n' "$base"
}

# ---------------------------------------------------------------------------
# fragments — changelog.d/*.md fragments carry what the release path needs from them.
#
# land-release.sh folds every fragment verbatim under one new release heading, so a fragment's lines become
# CHANGELOG.md lines. Two defects then show only at release time; this fails them at the fragment instead:
#   1. A `size-budget-raise:` marker line (a list bullet may precede it) that is not exactly
#      `size-budget-raise: <path> <old>→<new> <reason>` with <path> a row of --config. size-ratchet greps that
#      text, so an ASCII `->`, two files on one line or a bare file name never approves the raise and the release
#      commit fails RATCHET. A line is a marker attempt only when it starts with the marker word and carries a
#      digit; prose that merely names the marker is not one.
#   2. A `## ` heading: publish and release.yml end a release's notes at the next one, silently cutting the rest.
# Checks <dir>/*.md; a missing <dir> or no fragment is ok (changelog.d leaves the tree once every fragment has
# landed). Run by land-release.sh before it stamps, .githooks/pre-commit on the staged blobs, the pre-push fast
# gates and CI: one implementation of the rules.
# ---------------------------------------------------------------------------
cmd_fragments() {
  local config="" dir="" f line path rows="" n=0 fail=0
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --config) config="${2:-}"; shift 2 ;;
      -*) die "fragments: unknown option: $1" ;;
      *) [ -z "$dir" ] || die "fragments: unexpected extra argument: $1"; dir="$1"; shift ;;
    esac
  done
  [ -n "$dir" ] || die "fragments: a fragment directory is required"
  if [ -n "$config" ]; then
    [ -f "$config" ] || die "fragments: config not found: $config (fail closed)"
    rows="$(cut -f1 "$config")"
  fi
  for f in "$dir"/*.md; do
    [ -f "$f" ] || continue
    n=$((n + 1))
    if LC_ALL=C grep -q '^## ' "$f"; then
      printf 'FRAGMENT FAIL: %s has a "## " heading; use "### " (the release notes end at the next "## ")\n' "${f##*/}" >&2
      fail=1
    fi
    while IFS= read -r line; do
      path="$(printf '%s\n' "$line" | LC_ALL=C sed -nE 's/^size-budget-raise: ([^[:space:]]+) [0-9]+→[0-9]+ [^[:space:]].*$/\1/p')"
      if [ -z "$path" ]; then
        printf 'FRAGMENT FAIL: %s: want "size-budget-raise: <path> <old>→<new> <reason>" (one file per line, the → arrow), got: %s\n' \
          "${f##*/}" "${line:0:100}" >&2
        fail=1
      elif [ -n "$config" ] && ! grep -qxF -- "$path" <<<"$rows"; then
        printf 'FRAGMENT FAIL: %s: marker path %s is not a row of %s (use the full path written there)\n' "${f##*/}" "$path" "$config" >&2
        fail=1
      fi
    done < <(LC_ALL=C sed -nE 's/^[-*+>[:space:]]*(size-budget-raise:.*[0-9].*)$/\1/p' "$f")
    while IFS= read -r line; do
      grep -qE '^scorecard-row-drop: [a-z0-9]+(-[a-z0-9]+)* [^[:space:]]' <<<"$line" || {
        printf 'FRAGMENT FAIL: %s: want "scorecard-row-drop: <id> <reason>", got: %s\n' "${f##*/}" "${line:0:100}" >&2
        fail=1
      }
    done < <(LC_ALL=C sed -nE 's/^[-*+>[:space:]]*(scorecard-row-drop:.*)$/\1/p' "$f")
  done
  [ "$fail" -eq 0 ] || die "fragments: fix the fragment(s) above; the release would fail on them"
  printf 'fragments: ok (%d checked)\n' "$n"
}

# ---------------------------------------------------------------------------
# binaries — extension-scoped block on committed images/media/fonts/archives
# and common compiled build output, so the "committed screenshot" bloat class
# (and its cousins — 1.1GB of committed screenshots, a 3.75MB file committed
# 457 times, in the owner's separate audited project) can never land here.
#
# Deliberately NOT a raw-size check: a large but legitimate TEXT artifact (an
# evals.json fixture, a long transcript) is fine at any size; a screenshot is
# wrong at any size. Scans only git-TRACKED files (`git ls-files`), so an
# untracked/gitignored build directory never trips it — matching content is
# never read, only the tracked path's extension.
#
# A small, reasoned, path-scoped allowlist at <root>/scripts/binaries-allowlist.tsv
# exempts a genuinely-committed binary (one row per exact tracked path, blank/
# comment lines ignored); missing or empty means zero exemptions — the safe
# default, not a fail-closed condition (unlike cmd_privacy's banlist, an
# absent allowlist here is stricter, not weaker). Every other tracked file at a
# banned extension fails, naming the path and where it belongs instead.
#
# ONE IMPLEMENTATION: the scan itself lives in the SHIPPED skill script
# `deep-code-review/scripts/binaries_gate.py` (stdlib, `--selftest`), resolved
# from THIS repo's own tree (CI_GATES_REPO_ROOT), never from `<root>` (the
# directory being SCANNED, which is a throwaway fixture in the self-tests and
# has no skill tree of its own). Installed targets that opt into
# `install.sh --with-gates` run the identical script via `scripts/dcr-gates.sh`
# — one scan, two callers.
# ---------------------------------------------------------------------------
cmd_binaries() {
  local -a roots=()
  while [ "$#" -gt 0 ]; do
    case "$1" in
      -*) die "binaries: unknown option: $1" ;;
      *) roots+=("$1"); shift ;;
    esac
  done
  [ "${#roots[@]}" -eq 1 ] || die "binaries: exactly one root directory is required"
  local root="${roots[0]}"
  [ -d "$root" ] || die "binaries: root not found: $root (fail closed)"

  local script="${CI_GATES_REPO_ROOT}/.claude/skills/deep-code-review/scripts/binaries_gate.py"
  [ -f "$script" ] || die "binaries: shipped binaries_gate.py not found at $script (fail closed)"
  python3 "$script" "$root"
}

# ---------------------------------------------------------------------------
# mustload — frozen per-archetype MUST-LOAD token-est ceilings, extending the
# size gate's freeze-ratchet policy to deep-code-review/SKILL.md's
# "Archetype -> load map" table: every archetype names a set of MUST-LOAD
# references an agent reads before touching any project code. This gate sums
# each archetype's token-est (chars/4, matching skill-authoring-and-size.md's
# "a token estimate of chars/4 is enough") and pins it in
# scripts/mustload-budgets.tsv.
#
# POLICY = FREEZE-RATCHET, same as cmd_size: a ceiling is the archetype's
# CURRENT must-load total at adoption (GREEN today), and only ever moves DOWN
# as references are split/trimmed (P1b), never up. This makes the
# already-mandatory read cost visible and reducible — most notably the web
# archetype's ~93K-token must-load tax, the single biggest context-hoarding
# cost this suite measured. It does NOT replace the coverage floor
# (cmd_enumeration / cmd_routing's routed-reference check): no ref is ever
# dropped to satisfy a ceiling here, only measured.
#
# Fails closed in BOTH directions, mirroring cmd_size: an archetype in
# SKILL.md's load map with no row in the config is a failure (a new/renamed
# archetype must declare a ceiling), and a config row naming an archetype the
# load map no longer defines is also a failure (a stale entry cannot silently
# stop being checked). Plain indexed arrays only (no `declare -A`): the
# repo's own local bash is 3.2, which has no associative arrays.
#
# Also enforces the Phase 0-2 MANDATORY FLOOR: the refs every review loads
# regardless of archetype, per SKILL.md's own "| Phase | Does | Load |" table
# (never a second hardcoded copy of that list here). Refs named in phase
# 0/1/2's Load column are LIGHT-set; a ref suffixed literally with "on FULL"
# in that same cell is FULL-only, added on top of LIGHT. A ref suffixed
# literally with " when " (e.g. "`method-situational.md` when a gate verdict is
# disputed") is CONDITIONAL: a routed sub-file loaded only on its stated
# trigger, so it is excluded from both floors but must still exist on disk
# (fail closed). Each OCCURRENCE is classified by the text right after it, so
# a cell naming a ref both plain and "when"-qualified counts it. The set of
# refs allowed to be conditional is pinned explicitly (`phase-conditional
# <TAB><ref>` rows in the config): a " when " ref with no pin, a pinned ref
# the table also names unconditionally, and a pin the table no longer names
# all fail closed. Placeholders such as `lang-*.md` name no concrete file and
# are not parsed at all. SKILL.md's own byte count is always included (it is
# read to reach the table at all); when the tables live in references/full-map.md,
# that file's byte count is counted instead (the slim SKILL.md is bounded by the
# routing --max-bytes gate and scripts/test_slim_skill_fast_path.py).
# Enforced against `phase-floor-light` / `phase-floor-full` rows in the same
# config as an EXACT-EQUALITY ratchet: a floor above its pin fails (shrink the
# refs), and a floor below its pin fails too (re-pin the row down), so every
# cut is locked in by the same commit that makes it. Fails closed if the
# phase table can't be found/parsed, or if a named ref isn't on disk.
# ---------------------------------------------------------------------------
cmd_mustload() {
  local config="" root=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --config) config="${2:-}"; shift 2 ;;
      --config=*) config="${1#*=}"; shift ;;
      -*) die "mustload: unknown option: $1" ;;
      *) [ -z "$root" ] || die "mustload: unexpected extra argument: $1"; root="$1"; shift ;;
    esac
  done
  [ -n "$config" ] || die "mustload: --config <file> is required (fail closed)"
  [ -f "$config" ] || die "mustload: config not found: $config (fail closed)"
  [ -n "$root" ] || die "mustload: <root> directory is required (fail closed)"
  [ -d "$root" ] || die "mustload: root not found: $root (fail closed)"

  local skill_md="$root/.claude/skills/deep-code-review/SKILL.md"
  local refs_dir="$root/.claude/skills/deep-code-review/references"
  [ -f "$skill_md" ] || die "mustload: SKILL.md not found: $skill_md (fail closed)"
  # The load-map and phase tables live in references/full-map.md when the skill ships one
  # (SKILL.md is then the slim fast path); otherwise in SKILL.md itself.
  local map_md="$skill_md"
  if [ -f "$refs_dir/full-map.md" ]; then map_md="$refs_dir/full-map.md"; fi

  # Parse actionable config rows (archetype<TAB>ceiling-tokens); blank/comment
  # lines are skipped. Plain parallel arrays, aligned by index.
  # `phase-conditional<TAB><ref>.md` rows are a third namespace: the explicit
  # allow-list of Phase 0-2 refs permitted to carry the " when " qualifier
  # (kept out of both arrays below so the archetype checks never see them).
  local -a cfg_archetypes=() cfg_ceilings=() cfg_conditional=()
  local _line _trimmed _a _c _k
  while IFS= read -r _line || [ -n "$_line" ]; do
    _trimmed="${_line#"${_line%%[![:space:]]*}"}"
    case "$_trimmed" in
      ''|'#'*) continue ;;
    esac
    _a="${_trimmed%%$'\t'*}"
    [ "$_a" != "$_trimmed" ] \
      || die "mustload: malformed row (no TAB separator) in $config: $_trimmed"
    _c="${_trimmed#*$'\t'}"
    if [ "$_a" = "phase-conditional" ]; then
      grep -qE '^[A-Za-z0-9._-]+\.md$' <<<"$_c" \
        || die "mustload: malformed phase-conditional ref \"$_c\" in $config (fail closed)"
      if [ "${#cfg_conditional[@]}" -gt 0 ]; then
        for _k in "${cfg_conditional[@]}"; do
          [ "$_k" != "$_c" ] || die "mustload: duplicate phase-conditional row for $_c in $config (fail closed)"
        done
      fi
      cfg_conditional+=("$_c")
      continue
    fi
    case "$_c" in
      ''|*[!0-9]*) die "mustload: malformed ceiling \"$_c\" for $_a in $config (fail closed)" ;;
    esac
    cfg_archetypes+=("$_a")
    cfg_ceilings+=("$_c")
  done < "$config"
  [ "${#cfg_archetypes[@]}" -gt 0 ] \
    || die "mustload: config has no actionable rows (only blanks/comments): $config"

  # Parse SKILL.md's "Archetype -> load map" table: the ONLY definition of
  # which refs are must-load per archetype (never a second hardcoded copy in
  # this script). Every data row between the header and the first line that
  # is no longer part of the table.
  local -a disk_archetypes=() disk_totals=()
  local fail=0
  local rowline inrow=0 archetype refs_field refs_list rf rc rt total
  while IFS= read -r rowline; do
    case "$rowline" in
      '| Archetype | Default domains | Must-load refs |') inrow=1; continue ;;
    esac
    [ "$inrow" -eq 1 ] || continue
    case "$rowline" in
      '|---'*) continue ;;
      '|'*)
        archetype="$(printf '%s' "$rowline" | awk -F'|' '{print $2}' \
          | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"
        refs_field="$(printf '%s' "$rowline" | awk -F'|' '{print $4}')"
        [ -n "$archetype" ] || die "mustload: unparseable load-map row in $map_md: $rowline"
        disk_archetypes+=("$archetype")

        refs_list="$(printf '%s' "$refs_field" \
          | grep -oE '`[A-Za-z0-9._-]+\.md`' | tr -d '`')"
        total=0
        for rf in $refs_list; do
          if [ ! -f "$refs_dir/$rf" ]; then
            printf 'MUSTLOAD MISSING REF: archetype "%s" names references/%s, not on disk (fail closed)\n' \
              "$archetype" "$rf" >&2
            fail=1
            continue
          fi
          rc="$(LC_ALL=C wc -c < "$refs_dir/$rf" | tr -d '[:space:]')"
          rt=$(( rc / 4 ))
          total=$(( total + rt ))
        done
        disk_totals+=("$total")
        ;;
      *) inrow=0 ;;
    esac
  done < "$map_md"
  [ "${#disk_archetypes[@]}" -gt 0 ] \
    || die "mustload: no Archetype -> load map table rows found in $map_md (fail closed)"

  # ---------------------------------------------------------------------------
  # Phase 0-2 mandatory floor: parse SKILL.md's "| Phase | Does | Load |"
  # table (the ONLY definition of what every review loads regardless of
  # archetype -- never a second hardcoded copy here). Only phase rows 0, 1,
  # 2 count toward the floor (3 Adversarial onward is not part of the
  # unconditional Phase 0-2 setup). A backtick-quoted ref immediately
  # followed by the literal " on FULL" qualifier is FULL-only; one followed by
  # the literal " when " qualifier is CONDITIONAL (loaded only on its stated
  # trigger: existence-checked, never counted); every other backtick-quoted
  # ref in those rows is LIGHT (loaded on every scope).
  # ---------------------------------------------------------------------------
  local -a floor_light_refs=() floor_full_only_refs=() floor_cond_refs=()
  local phrow inphase=0 phase_field load_field floor_reflist frf btick
  local fi fj in_light in_full in_cond ff already floor_occ occ_kind
  # Which of the mandatory phase rows 0, 1, 2 were actually parsed. A row
  # renamed out of the "<digit> <name>" shape (e.g. "1. Ground truth" or
  # "Phase 2 ...") would otherwise be skipped silently and shrink the floor
  # while the gate stays green -- so every one of the three must be seen.
  local seen_p0=0 seen_p1=0 seen_p2=0
  btick='`'
  while IFS= read -r phrow; do
    case "$phrow" in
      '| Phase | Does | Load |') inphase=1; continue ;;
    esac
    [ "$inphase" -eq 1 ] || continue
    case "$phrow" in
      '|---'*) continue ;;
      '|'*)
        phase_field="$(printf '%s' "$phrow" | awk -F'|' '{print $2}' \
          | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"
        case "$phase_field" in
          '0 '*) seen_p0=1 ;;
          '1 '*) seen_p1=1 ;;
          '2 '*) seen_p2=1 ;;
          *) continue ;;
        esac
        load_field="$(printf '%s' "$phrow" | awk -F'|' '{print $4}')"
        floor_reflist="$(printf '%s' "$load_field" \
          | grep -oE '`[A-Za-z0-9._-]+\.md`' | tr -d '`')"
        [ -n "$floor_reflist" ] \
          || die "mustload: phase \"$phase_field\" has no backtick-quoted refs in $map_md (fail closed)"
        # Classify each OCCURRENCE by the text that immediately follows it,
        # never the cell as a whole: a cell naming the same ref both plain and
        # "when"-qualified must count the plain occurrence (a whole-cell grep
        # for "`x` when " would drop it from the floor -- fail-open).
        floor_occ="$(printf '%s' "$load_field" | awk '{
          cell = $0
          while (match(cell, /`[A-Za-z0-9._-]+\.md`/)) {
            ref = substr(cell, RSTART + 1, RLENGTH - 2)
            cell = substr(cell, RSTART + RLENGTH)
            if (cell ~ /^ when /) print "cond " ref
            else if (cell ~ /^ on FULL/) print "full " ref
            else print "light " ref
          }
        }')"
        while IFS=' ' read -r occ_kind frf; do
          [ -n "$frf" ] || continue
          case "$occ_kind" in
            cond)
              # CONDITIONAL: never part of the floor on its own; resolved
              # against the pinned allow-list after every row is parsed.
              in_cond=0
              if [ "${#floor_cond_refs[@]}" -gt 0 ]; then
                for fi in "${!floor_cond_refs[@]}"; do
                  [ "${floor_cond_refs[$fi]}" = "$frf" ] && in_cond=1 && break
                done
              fi
              [ "$in_cond" -eq 1 ] || floor_cond_refs+=("$frf")
              ;;
            full)
              in_full=0
              if [ "${#floor_full_only_refs[@]}" -gt 0 ]; then
                for fi in "${!floor_full_only_refs[@]}"; do
                  [ "${floor_full_only_refs[$fi]}" = "$frf" ] && in_full=1 && break
                done
              fi
              [ "$in_full" -eq 1 ] || floor_full_only_refs+=("$frf")
              ;;
            *)
              in_light=0
              if [ "${#floor_light_refs[@]}" -gt 0 ]; then
                for fi in "${!floor_light_refs[@]}"; do
                  [ "${floor_light_refs[$fi]}" = "$frf" ] && in_light=1 && break
                done
              fi
              [ "$in_light" -eq 1 ] || floor_light_refs+=("$frf")
              ;;
          esac
        done <<<"$floor_occ"
        ;;
      *) inphase=0 ;;
    esac
  done < "$map_md"
  [ "${#floor_light_refs[@]}" -gt 0 ] \
    || die "mustload: no Phase 0-2 mandatory refs parsed from $map_md's Load column (fail closed)"
  local missing_phases=""
  [ "$seen_p0" -eq 1 ] || missing_phases="$missing_phases 0"
  [ "$seen_p1" -eq 1 ] || missing_phases="$missing_phases 1"
  [ "$seen_p2" -eq 1 ] || missing_phases="$missing_phases 2"
  [ -z "$missing_phases" ] \
    || die "mustload: Phase table in $map_md is missing mandatory phase row(s):$missing_phases (expected rows starting \"0 \", \"1 \", \"2 \"; fail closed)"

  # Conditional refs are an explicit, pinned allow-list (`phase-conditional`
  # rows), never whatever the table happens to mark " when " -- otherwise
  # re-qualifying a floor ref as conditional would drop it from the floor
  # with the gate still green. Four fail-closed checks:
  #   - a ref marked conditional but not pinned (an unreviewed floor exit);
  #   - a pinned ref that the table also names unconditionally (plain or
  #     "on FULL") -- it is counted into the floor, so the pin is stale;
  #   - a pinned ref the table no longer names at all (a dangling pin);
  #   - a purely conditional ref missing on disk (a dangling route).
  local pinned named_uncond named_cond
  if [ "${#floor_cond_refs[@]}" -gt 0 ]; then
    for fi in "${!floor_cond_refs[@]}"; do
      frf="${floor_cond_refs[$fi]}"
      named_uncond=0
      if [ "${#floor_light_refs[@]}" -gt 0 ]; then
        for fj in "${!floor_light_refs[@]}"; do
          [ "${floor_light_refs[$fj]}" = "$frf" ] && named_uncond=1 && break
        done
      fi
      if [ "${#floor_full_only_refs[@]}" -gt 0 ]; then
        for fj in "${!floor_full_only_refs[@]}"; do
          [ "${floor_full_only_refs[$fj]}" = "$frf" ] && named_uncond=1 && break
        done
      fi
      # Named unconditionally elsewhere: it is counted into the floor like
      # any other ref, and the pin check below reports a stale pin if one exists.
      [ "$named_uncond" -eq 0 ] || continue
      if [ ! -f "$refs_dir/$frf" ]; then
        printf 'MUSTLOAD FLOOR MISSING REF: Phase 0-2 conditional ref references/%s, not on disk (fail closed)\n' \
          "$frf" >&2
        fail=1
      fi
      pinned=0
      if [ "${#cfg_conditional[@]}" -gt 0 ]; then
        for fj in "${!cfg_conditional[@]}"; do
          [ "${cfg_conditional[$fj]}" = "$frf" ] && pinned=1 && break
        done
      fi
      if [ "$pinned" -eq 0 ]; then
        printf 'MUSTLOAD CONDITIONAL UNPINNED: Phase 0-2 ref references/%s is marked " when " but has no "phase-conditional" row in %s -- pin it, or load it unconditionally (fail closed)\n' \
          "$frf" "$config" >&2
        fail=1
      fi
    done
  fi
  if [ "${#cfg_conditional[@]}" -gt 0 ]; then
    for fj in "${!cfg_conditional[@]}"; do
      frf="${cfg_conditional[$fj]}"
      named_uncond=0
      named_cond=0
      if [ "${#floor_light_refs[@]}" -gt 0 ]; then
        for fi in "${!floor_light_refs[@]}"; do
          [ "${floor_light_refs[$fi]}" = "$frf" ] && named_uncond=1 && break
        done
      fi
      if [ "${#floor_full_only_refs[@]}" -gt 0 ]; then
        for fi in "${!floor_full_only_refs[@]}"; do
          [ "${floor_full_only_refs[$fi]}" = "$frf" ] && named_uncond=1 && break
        done
      fi
      if [ "${#floor_cond_refs[@]}" -gt 0 ]; then
        for fi in "${!floor_cond_refs[@]}"; do
          [ "${floor_cond_refs[$fi]}" = "$frf" ] && named_cond=1 && break
        done
      fi
      if [ "$named_uncond" -eq 1 ]; then
        printf 'MUSTLOAD CONDITIONAL NOW UNCONDITIONAL: pinned conditional ref references/%s is named without " when " in the Phase 0-2 table (counted into the floor) -- drop its "phase-conditional" row or re-qualify every occurrence (fail closed)\n' \
          "$frf" >&2
        fail=1
      elif [ "$named_cond" -eq 0 ]; then
        printf 'MUSTLOAD CONDITIONAL DANGLING: "phase-conditional" row for references/%s in %s, but the Phase 0-2 table does not name it (fail closed)\n' \
          "$frf" "$config" >&2
        fail=1
      fi
    done
  fi

  # Drop any FULL-only ref that's also LIGHT (already counted once in the
  # LIGHT total; never double-count it in the FULL delta).
  local -a floor_full_delta=()
  for fi in "${!floor_full_only_refs[@]}"; do
    ff="${floor_full_only_refs[$fi]}"
    already=0
    for fj in "${!floor_light_refs[@]}"; do
      [ "${floor_light_refs[$fj]}" = "$ff" ] && already=1 && break
    done
    [ "$already" -eq 1 ] || floor_full_delta+=("$ff")
  done

  # SKILL.md's own bytes: read unconditionally to reach the table, so every
  # review's floor includes it.
  local skill_rc skill_tok
  skill_rc="$(LC_ALL=C wc -c < "$skill_md" | tr -d '[:space:]')"
  # With a full-map.md the floor counts the map file (the file read to reach the tables); the slim SKILL.md
  # is paid on every invocation and is bounded separately (routing --max-bytes, test_slim_skill_fast_path.py).
  if [ "$map_md" != "$skill_md" ]; then
    skill_rc="$(LC_ALL=C wc -c < "$map_md" | tr -d '[:space:]')"
  fi
  skill_tok=$(( skill_rc / 4 ))

  local floor_light_total="$skill_tok" floor_full_total
  for fi in "${!floor_light_refs[@]}"; do
    rf="${floor_light_refs[$fi]}"
    if [ ! -f "$refs_dir/$rf" ]; then
      printf 'MUSTLOAD FLOOR MISSING REF: Phase 0-2 floor names references/%s, not on disk (fail closed)\n' \
        "$rf" >&2
      fail=1
      continue
    fi
    rc="$(LC_ALL=C wc -c < "$refs_dir/$rf" | tr -d '[:space:]')"
    floor_light_total=$(( floor_light_total + rc / 4 ))
  done
  floor_full_total="$floor_light_total"
  for fi in "${!floor_full_delta[@]}"; do
    rf="${floor_full_delta[$fi]}"
    if [ ! -f "$refs_dir/$rf" ]; then
      printf 'MUSTLOAD FLOOR MISSING REF: Phase 0-2 floor names references/%s, not on disk (fail closed)\n' \
        "$rf" >&2
      fail=1
      continue
    fi
    rc="$(LC_ALL=C wc -c < "$refs_dir/$rf" | tr -d '[:space:]')"
    floor_full_total=$(( floor_full_total + rc / 4 ))
  done

  # 1) Every archetype the load map defines must have a config row.
  local i j found ceiling archetype2
  for i in "${!disk_archetypes[@]}"; do
    archetype="${disk_archetypes[$i]}"
    found=0
    for j in "${!cfg_archetypes[@]}"; do
      [ "${cfg_archetypes[$j]}" = "$archetype" ] && { found=1; break; }
    done
    if [ "$found" -eq 0 ]; then
      printf 'MUSTLOAD MISSING BUDGET: archetype "%s" has no row in %s (fail closed)\n' \
        "$archetype" "$config" >&2
      fail=1
    fi
  done

  # 2) Every config row must resolve to a load-map archetype and stay at/under
  #    its frozen ceiling. `phase-floor-light` / `phase-floor-full` are a
  #    separate namespace (checked in step 3 below), not archetypes.
  for j in "${!cfg_archetypes[@]}"; do
    archetype2="${cfg_archetypes[$j]}"
    case "$archetype2" in
      phase-floor-light|phase-floor-full) continue ;;
    esac
    ceiling="${cfg_ceilings[$j]}"
    found=0
    for i in "${!disk_archetypes[@]}"; do
      if [ "${disk_archetypes[$i]}" = "$archetype2" ]; then
        found=1
        total="${disk_totals[$i]}"
        break
      fi
    done
    if [ "$found" -eq 0 ]; then
      printf 'MUSTLOAD DANGLING: archetype "%s" in %s is not in SKILL.md'"'"'s load map (fail closed)\n' \
        "$archetype2" "$config" >&2
      fail=1
      continue
    fi
    if [ "$total" -gt "$ceiling" ]; then
      printf 'MUSTLOAD FAIL: archetype "%s" must-load totals %s tokens (ceiling %s) -- ratchet violated; shrink or split refs (P1b)\n' \
        "$archetype2" "$total" "$ceiling" >&2
      fail=1
    fi
  done

  # 3) Phase 0-2 mandatory floor: `phase-floor-light` / `phase-floor-full`
  #    rows are required in the config and must stay at/under their frozen
  #    ceiling, same ratchet direction as the per-archetype rows above.
  local floor_light_ceiling="" floor_full_ceiling=""
  for j in "${!cfg_archetypes[@]}"; do
    case "${cfg_archetypes[$j]}" in
      phase-floor-light) floor_light_ceiling="${cfg_ceilings[$j]}" ;;
      phase-floor-full) floor_full_ceiling="${cfg_ceilings[$j]}" ;;
    esac
  done
  if [ -z "$floor_light_ceiling" ]; then
    printf 'MUSTLOAD FLOOR MISSING BUDGET: no "phase-floor-light" row in %s (fail closed)\n' \
      "$config" >&2
    fail=1
  elif [ "$floor_light_total" -gt "$floor_light_ceiling" ]; then
    printf 'MUSTLOAD FLOOR FAIL: phase-floor-light totals %s tokens (ceiling %s) -- ratchet violated; shrink Phase 0-2 mandatory refs\n' \
      "$floor_light_total" "$floor_light_ceiling" >&2
    fail=1
  elif [ "$floor_light_total" -lt "$floor_light_ceiling" ]; then
    printf 'MUSTLOAD FLOOR BELOW PIN: phase-floor-light totals %s tokens (pin %s) -- exact-equality ratchet; re-pin the row down to %s\n' \
      "$floor_light_total" "$floor_light_ceiling" "$floor_light_total" >&2
    fail=1
  fi
  if [ -z "$floor_full_ceiling" ]; then
    printf 'MUSTLOAD FLOOR MISSING BUDGET: no "phase-floor-full" row in %s (fail closed)\n' \
      "$config" >&2
    fail=1
  elif [ "$floor_full_total" -gt "$floor_full_ceiling" ]; then
    printf 'MUSTLOAD FLOOR FAIL: phase-floor-full totals %s tokens (ceiling %s) -- ratchet violated; shrink Phase 0-2 mandatory refs\n' \
      "$floor_full_total" "$floor_full_ceiling" >&2
    fail=1
  elif [ "$floor_full_total" -lt "$floor_full_ceiling" ]; then
    printf 'MUSTLOAD FLOOR BELOW PIN: phase-floor-full totals %s tokens (pin %s) -- exact-equality ratchet; re-pin the row down to %s\n' \
      "$floor_full_total" "$floor_full_ceiling" "$floor_full_total" >&2
    fail=1
  fi

  [ "$fail" -eq 0 ] \
    || die "mustload: one or more archetypes/floors exceed their frozen ceiling, a floor is off its exact pin, a conditional ref is unpinned/stale, or a row is un-budgeted/dangling"
  printf 'mustload: ok (%d archetype(s) within ceiling; phase floor LIGHT %s/%s, FULL %s/%s; %d pinned conditional ref(s))\n' \
    "$(( ${#cfg_archetypes[@]} - 2 ))" "$floor_light_total" "$floor_light_ceiling" \
    "$floor_full_total" "$floor_full_ceiling" "${#cfg_conditional[@]}"
}

# ---------------------------------------------------------------------------
# rules — rule-enforcement lint. A "hard rule" is a line in a SKILL.md or in the project's AGENTS.md with
# uppercase MUST/NEVER/ALWAYS or a bold leading "Never". It is enforced when
# its blank-line-bounded paragraph names a mechanism (scripts/, ci-gates,
# evals, hook) or is marked advisory/enforced. Heuristic by design (prose
# lint, not proof the mechanism works); fenced code and MUST-LOAD are skipped.
# Existing debt lives in --baseline (path<TAB>rule line); only rules absent
# from it fail, so debt never blocks but cannot grow.
# ---------------------------------------------------------------------------
rules_scan() {
  local f
  for f in "$1"/.claude/skills/*/SKILL.md "$1"/AGENTS.md; do
    [ -f "$f" ] || continue
    # awk-v-ok: one SKILL.md or AGENTS.md path
    awk -v P="${f#"$1"/}" '
      function flush(  i) {
        if (!(para ~ /scripts\/|ci-gates|evals?\/|evals\.json|[Hh]ook|[Aa]dvisory|[Ee]nforced/))
          for (i = 1; i <= n; i++) print P "\t" rl[i]
        para = ""; n = 0
      }
      /^[[:space:]]*```/ { fence = !fence; next }
      fence { next }
      /^[[:space:]]*$/ { flush(); next }
      { para = para "\n" $0; t = $0; gsub(/MUST-LOAD/, "", t)
        if (t ~ /(^|[^A-Za-z])(MUST|NEVER|ALWAYS)([^A-Za-z]|$)/ || t ~ /^[-* ]*\*\*Never/) {
          sub(/^[[:space:]]+/, "", t); rl[++n] = substr(t, 1, 160) } }
      END { flush() }' "$f"
  done | LC_ALL=C sort -u
}

# A rule number used twice under one heading of AGENTS.md (outside code fences). "1." is exempt: markdown
# auto-numbering writes every item as 1, and a second list under one heading restarts there.
rules_dupes() {
  [ -f "$1/AGENTS.md" ] || return 0
  awk '
    /^[[:space:]]*(```|~~~)/ { m = $0; sub(/^[[:space:]]*/, "", m); m = substr(m, 1, 3)
      if (fence == "") fence = m; else if (m == fence) fence = ""; next }
    fence != "" { next }
    /^#/ || /^1[.)] / { split("", seen); next }
    /^[0-9]+[.)] / { n = $0; sub(/[.)].*/, "", n)
      if (n + 0 > 1 && (n in seen)) printf "AGENTS.md:%d duplicate rule number %s (first on line %d)\n", NR, n, seen[n]
      else seen[n] = NR }' "$1/AGENTS.md"
}

cmd_rules() {
  local baseline="" base="" list=0 root=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --baseline) baseline="${2:-}"; shift 2 ;;
      --base) base="${2:-}"; shift 2 ;;
      --list) list=1; shift ;;
      -*) die "rules: unknown option: $1" ;;
      *) [ -z "$root" ] || die "rules: unexpected extra argument: $1"; root="$1"; shift ;;
    esac
  done
  [ -n "$root" ] && [ -d "$root" ] || die "rules: <root> directory is required (fail closed)"
  local cur new
  cur="$(rules_scan "$root")"
  if [ "$list" -eq 1 ]; then printf '%s\n' "$cur"; return 0; fi
  [ -n "$baseline" ] && [ -f "$baseline" ] || die "rules: --baseline <file> is required and must exist (fail closed)"
  local dup; dup="$(rules_dupes "$root")"
  [ -z "$dup" ] || { printf '%s\n' "$dup" >&2; die "rules: duplicate rule number(s) in AGENTS.md"; }
  # comm in the C locale like the sorts that feed it: a UTF-8 collation orders these rows differently and comm then sees unsorted input
  new="$(LC_ALL=C comm -23 <(printf '%s\n' "$cur") <(LC_ALL=C sort -u "$baseline"))"
  if [ -n "$new" ]; then
    printf 'RULE UNENFORCED (new): name a mechanism (scripts/, ci-gates, evals, hook) in the same paragraph or mark it advisory:\n%s\n' "$new" >&2
    die "rules: new hard rule(s) without a named mechanism"
  fi
  if [ -n "$base" ]; then
    git -C "$root" rev-parse --verify --quiet "${base}^{commit}" >/dev/null \
      || die "rules: base ref \"$base\" does not resolve to a commit (fail closed)"
    local rel grown
    rel="$(cd "$(dirname "$baseline")" && pwd)/$(basename "$baseline")"; rel="${rel#"$(cd "$root" && pwd)"/}"
    if git -C "$root" cat-file -e "${base}:${rel}" 2>/dev/null; then
      grown="$(LC_ALL=C comm -13 <(git -C "$root" show "${base}:${rel}" | LC_ALL=C sort -u) <(LC_ALL=C sort -u "$baseline"))"
      range_log="$(git -C "$root" log --format=%B "${base}..HEAD")"  # capture first: `git log | grep -q` SIGPIPEs under pipefail
      if [ -n "$grown" ] && ! grep -q '^rule-baseline-raise: .\+' <<<"$range_log"; then
        printf '%s\n' "$grown" >&2
        die "rules: baseline grew vs $base without a 'rule-baseline-raise: <reason>' commit-message line"
      fi
    fi
  fi
  printf 'rules: ok (%d hard rule(s) without a named mechanism, all baselined; none new)\n' \
    "$(printf '%s\n' "$cur" | grep -c . || true)"
}

# ---------------------------------------------------------------------------
# tests-wired — every scripts/test_*.py and scripts/test-*.sh is run by CI.
#
# A per-feature test that no CI step runs never fails a build (the #1592 audit found dozens). A test counts as run
# when its basename is named on a non-comment line of a scripts/ci-tests.d/*.sh registration or a
# .github/workflows/*.yml, or of a test that is itself run (scripts/test-ci-gates.sh runs many per-feature files one
# level down); or when <allowlist> has a `<name><TAB><reason>` row for it (reason required; `#` comments and blank
# lines ignored). A row naming no test, or a test CI already runs, FAILS too, so the list only shrinks.
# Limit: matches the basename; a name inside a string counts as run, and a path built by string concatenation is
# missed (a false orphan: name the file whole). The reachability walk is one awk program: the regression
# test is scripts/test-tests-wired.sh (planted orphan, stale row, missing reason).
# ---------------------------------------------------------------------------
cmd_tests_wired() {
  local allow="" root="" all run allowed orphans stale gone total listed bad=0 name reason
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --allowlist) allow="${2:-}"; shift 2 ;;
      -*) die "tests-wired: unknown option: $1" ;;
      *) [ -z "$root" ] || die "tests-wired: unexpected extra argument: $1"; root="$1"; shift ;;
    esac
  done
  [ -n "$allow" ] && [ -n "$root" ] || die "tests-wired: --allowlist <file> and <root> are required"
  [ -f "$allow" ] || die "tests-wired: allowlist not found: $allow (fail closed)"
  [ -d "$root/scripts/ci-tests.d" ] || die "tests-wired: $root/scripts/ci-tests.d not found (fail closed)"
  all="$(cd "$root/scripts" && shopt -s nullglob && printf '%s\n' test_*.py test-*.sh | LC_ALL=C sort -u)"
  [ -n "$all" ] || die "tests-wired: no scripts/test_*.py or scripts/test-*.sh under $root (fail closed)"
  # Roots are the registration files and workflows; every other file read is a test, whose named tests join the run set.
  # shellcheck disable=SC2016  # awk program, not shell
  run="$(cd "$root" && shopt -s nullglob && awk '
    { sub(/(^|[ \t])#.*/, "") }
    { n = split($0, w, "[^A-Za-z0-9_./-]+")
      for (i = 1; i <= n; i++) {
        t = w[i]; sub(/.*\//, "", t)
        if (t !~ /^test[_-].*\.(py|sh)$/) continue
        b = FILENAME; sub(/.*\//, "", b)
        if (FILENAME ~ /^(scripts\/ci-tests\.d|\.github\/workflows)\//) b = "."
        refs[b] = refs[b] " " t } }
    END { n = split(refs["."], q, " ")
      for (h = 1; h <= n; h++) {
        t = q[h]; if (t in seen) continue
        seen[t] = 1; print t
        m = split(refs[t], r, " "); for (j = 1; j <= m; j++) q[++n] = r[j] } }
  ' scripts/ci-tests.d/*.sh .github/workflows/*.yml scripts/test_*.py scripts/test-*.sh /dev/null | LC_ALL=C sort -u)" || die "tests-wired: cannot scan $root (fail closed)"
  allowed=""
  while IFS=$'\t' read -r name reason || [ -n "$name" ]; do
    case "$name" in ''|'#'*) continue ;; esac
    [ -n "$reason" ] || { printf 'tests-wired: FAIL %s: allowlist row has no reason (name<TAB>reason)\n' "$name"; bad=1; }
    allowed="$allowed$name"$'\n'
  done <"$allow"
  allowed="$(printf '%s' "$allowed" | LC_ALL=C sort -u)"
  # comm in the C locale like the sorts above: a UTF-8 collation orders `_` and `-` differently and comm then sees unsorted input
  orphans="$(LC_ALL=C comm -23 <(printf '%s\n' "$all") <(printf '%s\n%s\n' "$run" "$allowed" | LC_ALL=C sort -u))"
  gone="$(LC_ALL=C comm -13 <(printf '%s\n' "$all") <(printf '%s\n' "$allowed"))"
  stale="$(LC_ALL=C comm -12 <(printf '%s\n' "$run") <(printf '%s\n' "$allowed"))"
  while IFS= read -r name; do
    [ -z "$name" ] || { printf 'tests-wired: FAIL scripts/%s is run by no CI step: name it in scripts/ci-tests.d/<slug>.sh (one command line), or add a `name<TAB>reason` row to %s\n' "$name" "$allow"; bad=1; }
  done <<<"$orphans"
  while IFS= read -r name; do
    [ -z "$name" ] || { printf 'tests-wired: FAIL %s: allowlist row names no scripts/test_*.py or scripts/test-*.sh (delete the row)\n' "$name"; bad=1; }
  done <<<"$gone"
  while IFS= read -r name; do
    [ -z "$name" ] || { printf 'tests-wired: FAIL %s: allowlisted but CI already runs it (delete the row)\n' "$name"; bad=1; }
  done <<<"$stale"
  [ "$bad" -eq 0 ] || exit 1
  total="$(printf '%s\n' "$all" | awk 'END { print NR }')"; listed="$(printf '%s' "$allowed" | awk 'NF { n++ } END { print n + 0 }')"
  printf 'tests-wired: ok (%d tests: %d run by CI, %d allowlisted)\n' "$total" "$((total - listed))" "$listed"
}

# ---------------------------------------------------------------------------
# rails — every guard/hook script records an owner, a reason and a review date (#1592).
#
# A rail is a script under .claude/skills/*/scripts/ that blocks or warns an agent: its name ends in _guard, _gate, _cap
# or _hook, or a .claude/skills/*/templates/*.settings.json runs it as a hook command. Each carries one line in its first
# 10 lines: `# rail: owner=<skill or role>, why=<one clause>, review=YYYY-MM-DD` (a role, never a person). A rail with no
# such line, an empty or missing field, or a review date that is not a real calendar day FAILS, so a new guard cannot
# land unowned; any other script that carries the line is checked too. A past review date does NOT fail the gate (that
# would break every PR on one day): `--audit` lists the rails past it for the owner to confirm (bump review=) or retire,
# and never removes one. No firing log is shared by the rails (reply_cap, handback_cap and file_finding each keep a
# private one), so --audit prints no firing counts and calls no rail "never-firing": that needs a shared log first.
# Limit: a hook wired only in a user's own settings, not a shipped template, is in the set only if it is named like a rail.
# The regression test is scripts/test-rails.sh.
# ---------------------------------------------------------------------------
cmd_rails() {
  local audit=0 root=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --audit) audit=1; shift ;;
      -*) die "rails: unknown option: $1" ;;
      *) [ -z "$root" ] || die "rails: unexpected extra argument: $1"; root="$1"; shift ;;
    esac
  done
  [ -n "$root" ] || die "rails: <root> is required"
  [ -d "$root/.claude/skills" ] || die "rails: $root/.claude/skills not found (fail closed)"
  python3 - "$root" "$audit" <<'PY'
import datetime, glob, itertools, json, os, re, sys

root, audit = sys.argv[1], sys.argv[2] == "1"
wired = set()  # basenames a shipped hook template runs
for p in glob.glob(root + "/.claude/skills/*/templates/*.settings.json"):
    for group in json.load(open(p, encoding="utf-8")).get("hooks", {}).values():
        for entry in group:
            for hook in entry.get("hooks", []):
                wired.update(re.findall(r"[\w.-]+\.(?:py|sh)\b", hook.get("command", "")))
named = re.compile(r"_(guard|gate|cap|hook)\.(py|sh)$")
header = re.compile(r"# rail: owner=([^,]*), why=(.*), review=(.*)")
rails, bad = [], []
for f in sorted(glob.glob(root + "/.claude/skills/*/scripts/*")):
    if not os.path.isfile(f):
        continue
    with open(f, encoding="utf-8", errors="replace") as fh:
        lines = [l.rstrip("\n") for l in itertools.islice(fh, 10) if l.startswith("# rail:")]
    base, rel = os.path.basename(f), os.path.relpath(f, root)
    if not (lines or named.search(base) or base in wired):
        continue
    m = header.fullmatch(lines[0]) if len(lines) == 1 else None
    if not m:
        bad.append(f"{rel}: needs exactly one `# rail: owner=<skill or role>, why=<one clause>, review=YYYY-MM-DD` line in its first 10 lines")
        continue
    owner, why, review = (g.strip() for g in m.groups())
    try:
        due = datetime.date(*map(int, review.split("-"))) if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", review) else None
    except ValueError:
        due = None
    if not owner or not why:
        bad.append(f"{rel}: owner and why must not be empty")
    elif due is None:
        bad.append(f"{rel}: review={review!r} is not a real YYYY-MM-DD date")
    else:
        rails.append((rel, owner, why, due))
if not rails and not bad:
    bad.append("no guard or hook scripts under .claude/skills (fail closed)")
for b in bad:
    print("rails: FAIL " + b)
if bad:
    sys.exit(1)
print(f"rails: ok ({len(rails)} rails)")
if audit:
    today = datetime.date.today()
    late = [r for r in rails if r[3] < today]
    print(f"rails: audit {today}: {len(late)} of {len(rails)} past their review date")
    for rel, owner, why, due in late:
        print(f"  {rel}  owner={owner}  review={due}  why={why}")
    if late:
        print("  owner: confirm each (bump review= in its header) or retire it; this audit never removes a rail")
    print("rails: firing counts: none, no log of rail firings is shared (reply_cap, handback_cap and file_finding keep private ones), so no rail is called never-firing")
PY
}

# ---------------------------------------------------------------------------
# guard-registry — every installed hook and every gate has one row in one TSV (#1592).
#
# <file> (scripts/guard-registry.tsv) holds `<id><TAB><owner role><TAB><reason><TAB><review-by YYYY-MM-DD>[<TAB><fire log>]`; `#` comments and
# blank lines are ignored. A guard is a hook script a shipped .claude/skills/*/templates/*.settings.json runs (id `hook:<skill>/<script>`),
# a git hook install.sh writes under .githooks/ (id `hook:.githooks/<name>`), or a subcommand of this file (id `gate:<name>`). The gate FAILS on a
# guard with no row, an empty reason, an owner that is not a lowercase role slug (so an email, a "First Last" or an @handle is refused; a bare
# username is not caught), a review-by that is not a real calendar day, a duplicate row, or a row for a guard that no longer exists (delete
# it), so the table stays exactly the set that ships. A review-by in the past does NOT fail the gate (that would break every PR on one day).
# `--report [--days N]` is the read-only owner view (default N=30; run it on the machine whose logs matter): rows past review-by, and guards
# whose fire log (optional 5th column: a path, `~` and $VARs expanded, one `YYYY-MM-DD ...` line per fire) holds no line dated in the last N
# days. A guard with no fire log, or whose log is missing or holds no dated line, is `unknown`, never "zero fires". It opens the registry and
# the logs for reading only and never edits or deletes a row; the owner confirms (bumps review-by) or retires.
# It also FAILS on a `cmd_*` function with no dispatcher line of the shape `name) cmd_x "$@" ;;`, so a new gate cannot dodge the scan.
# Limit: a script no template wires (a CI-only gate script, a hook the owner wires by hand) is not a guard here; `rails` covers headers.
# The regression test is scripts/test-guard-registry.sh.
# ---------------------------------------------------------------------------
cmd_guard_registry() {
  local reg="" root="" report=0 days=30
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --registry) [ "$#" -ge 2 ] || die "guard-registry: --registry needs a value"; reg="$2"; shift 2 ;;
      --report) report=1; shift ;;
      --days) [ "$#" -ge 2 ] || die "guard-registry: --days needs a value"; days="$2"; shift 2 ;;
      -*) die "guard-registry: unknown option: $1" ;;
      *) [ -z "$root" ] || die "guard-registry: unexpected extra argument: $1"; root="$1"; shift ;;
    esac
  done
  [ -n "$reg" ] && [ -n "$root" ] || die "guard-registry: --registry <file> and <root> are required"
  [[ "$days" =~ ^[1-9][0-9]{0,4}$ ]] || die "guard-registry: --days wants a whole number from 1 to 99999, got: $days"
  [ -f "$reg" ] || die "guard-registry: registry not found: $reg (fail closed)"
  [ -d "$root/.claude/skills" ] || die "guard-registry: $root/.claude/skills not found (fail closed)"
  [ -f "$root/scripts/ci-gates.sh" ] || die "guard-registry: $root/scripts/ci-gates.sh not found (fail closed)"
  [ -f "$root/install.sh" ] || die "guard-registry: $root/install.sh not found (fail closed)"
  python3 - "$reg" "$root" "$report" "$days" <<'PY'
import datetime, glob, json, os, re, sys

reg, root, report, days = sys.argv[1], sys.argv[2], sys.argv[3] == "1", int(sys.argv[4])
today = datetime.date.today()


def day(s):
    """A real YYYY-MM-DD calendar day as a date, else None."""
    try:
        return datetime.date(*map(int, s.split("-"))) if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s) else None
    except ValueError:
        return None


skills, wired, guards = root + "/.claude/skills", set(), set()
pat = glob.escape(skills)  # a root with [ or * in its path must still glob
for p in glob.glob(pat + "/*/templates/*.settings.json"):  # basenames a shipped hook template runs (the rule `rails` uses)
    for group in json.load(open(p, encoding="utf-8")).get("hooks", {}).values():
        for entry in group:
            for hook in entry.get("hooks", []):
                wired.update(re.findall(r"[\w.-]+\.(?:py|sh)\b", hook.get("command", "")))
for name in wired:
    guards.update(f"hook:{f.split('/')[-3]}/{name}" for f in glob.glob(f"{pat}/*/scripts/{name}"))
guards.update(f"hook:.githooks/{n}" for n in re.findall(r'write_gate_file\s+"[^"]*"\s+"[^"]*/\.githooks/([\w-]+)"', open(root + "/install.sh", encoding="utf-8").read()))
gsrc = open(root + "/scripts/ci-gates.sh", encoding="utf-8").read()
gates = re.findall(r'^\s+([a-z][a-z0-9-]*)\) cmd_\w+ "\$@" ;;\s*$', gsrc, re.M)
guards.update(f"gate:{n}" for n in gates)

rows, bad = {}, []
if len(gates) != len(re.findall(r"^cmd_\w+\(\)", gsrc, re.M)):  # a dispatcher line in another shape would let a gate skip its row
    bad.append('scripts/ci-gates.sh: a cmd_ function has no dispatcher line like `name) cmd_x "$@" ;;` (write it that way so the scan sees it)')
for no, line in enumerate(open(reg, encoding="utf-8"), 1):
    if not line.strip() or line.lstrip().startswith("#"):
        continue
    f = [c.strip() for c in line.rstrip("\n").split("\t")]
    if not f[0]:
        bad.append(f"line {no}: row has no id")
    elif f[0] in rows:
        bad.append(f"{f[0]}: duplicate row (line {no})")
    elif len(f) > 5:
        bad.append(f"{f[0]}: {len(f)} columns, want id, owner, reason, review-by and an optional fire log")
    else:
        gid, owner, why, review, log = (f + [""] * 5)[:5]
        due = day(review)
        if not re.fullmatch(r"[a-z][a-z0-9-]*", owner):
            bad.append(f"{gid}: owner must be a lowercase role slug (a role, never a person), got {owner!a}")
        if not why:
            bad.append(f"{gid}: reason must not be empty")
        if due is None:
            bad.append(f"{gid}: review-by {review!a} is not a real YYYY-MM-DD date")
        rows[gid] = (owner, why, due, log)
bad += [f"{g} is a guard with no row: add `{g}<TAB>owner role<TAB>reason<TAB>review-by` to {reg}" for g in sorted(guards - set(rows))]
bad += [f"{g}: row names no guard that ships (delete the row)" for g in sorted(set(rows) - guards)]
if not guards:
    bad.append("no hook or gate found (fail closed)")
for b in bad:
    print("guard-registry: FAIL " + b)
if bad:
    sys.exit(1)
hooks = sum(g.startswith("hook:") for g in guards)
print(f"guard-registry: ok ({hooks} hooks, {len(guards) - hooks} gates)")
if report:
    cutoff = today - datetime.timedelta(days=days)

    def fires(path, name):
        """(fires since the cutoff, newest dated line) of a readable log that holds a dated line, else None = unknown (an emptied or rotated log too)."""
        try:
            with open(os.path.expanduser(os.path.expandvars(path)), encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            return None
        if os.path.basename(path) == "rail-fire.log":  # one shared log (rail_log.py): `<day> <guard>` lines and `<day> since`
            last = {w[1]: day(w[0]) for w in (l.split() for l in lines) if len(w) == 2}
            if last.get(name):
                return (int(last[name] >= cutoff), last[name])
            return (0, "never") if last.get("since") and last["since"] <= cutoff else None
        dated = [d for d in (day(l[:10]) for l in lines) if d]
        return (sum(d >= cutoff for d in dated), max(dated)) if dated else None

    seen = {g: fires(r[3], g.rsplit("/", 1)[-1][:-3]) if r[3] else None for g, r in rows.items()}
    late = [g for g in sorted(rows) if rows[g][2] < today]
    quiet = [g for g in sorted(rows) if seen[g] is not None and seen[g][0] == 0]
    print(f"guard-registry: report {today}, fire window {days} days")
    print(f"guard-registry: {len(late)} of {len(rows)} guards past review-by")
    for g in late:
        n = "unknown" if seen[g] is None else f"{seen[g][0]} in {days}d"
        print(f"  {g}  owner={rows[g][0]}  review-by={rows[g][2]}  fires={n}  why={rows[g][1]}")
    print(f"guard-registry: {len(quiet)} guards with a fire log fired 0 times in the last {days} days")
    for g in quiet:
        print(f"  {g}  owner={rows[g][0]}  log={rows[g][3]}  newest={seen[g][1]}")
    print(f"guard-registry: fires unknown for {sum(v is None for v in seen.values())} of {len(rows)} guards (no fire log registered, or the log is missing or holds no dated line)")
    print("  owner: confirm each listed guard (bump review-by) or retire it; this report never deletes or edits a row")
PY
}

# bench-size — tracked file count and bytes of a raw-output folder (docs/bench) may not grow.
# Config rows (TAB): <path> <files> <bytes> <YYYY-MM-DD> <note>. The first row for a path is the
# baseline; a later row for the same path is a dated acknowledgement of growth. The ceiling is the
# largest files and bytes across that path's rows; an acknowledgement row must be >= the baseline, and with
# --base <ref> the baseline row may not rise vs that ref's copy of the config. Counts the git index, so <root> must be a git root.
cmd_bench_size() {
  local config="" root="" base=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --config) [ "$#" -ge 2 ] || die "bench-size: --config needs a value"; config="$2"; shift 2 ;;
      --base) [ "$#" -ge 2 ] && [ -n "$2" ] || die "bench-size: --base needs a non-empty value (fail closed)"; base="$2"; shift 2 ;;
      -*) die "bench-size: unknown option: $1" ;;
      *) root="$1"; shift ;;
    esac
  done
  [ -f "$config" ] || die "bench-size: config not found: ${config:-<none>} (fail closed)"
  [ -d "$root" ] || die "bench-size: root not found: ${root:-<none>} (fail closed)"
  local rows=0 bad=0 path files bytes day note cf cb nf nb f2 b2 line bl
  local -a seen=()
  local bcfg="" croot rel have_base=0 hit
  # awk-v-ok: n is a numeric column index; awk -F'\t' keeps empty fields (read with a tab IFS would collapse them)
  fld() { awk -F'\t' -v n="$2" '{print $n}' <<<"$1"; }
  if [ -n "$base" ]; then
    git -C "$root" rev-parse --verify --quiet "${base}^{commit}" >/dev/null \
      || die "bench-size: base ref \"$base\" does not resolve to a commit (fail closed)"
    croot="$(cd "$root" && pwd)"; rel="$(cd "$(dirname "$config")" && pwd)/$(basename "$config")"
    case "$rel" in "$croot"/*) rel="${rel#"$croot"/}" ;; *) die "bench-size: config must live under root when --base is set" ;; esac
    bl="$(git -C "$root" ls-tree "$base" -- "$rel")" || die "bench-size: cannot read $base (fail closed)"
    hit=0
    # -z keeps non-ASCII paths unquoted; tr because BWK/macOS awk cannot split on NUL (a name holding a newline splits early: ponytail, ignored);
    # ENVIRON avoids awk -v backslash handling; awk always exits 0 so only a failing ls-tree trips pipefail
    [ -n "$bl" ] || hit="$(git -C "$root" ls-tree -r -z --name-only "$base" | tr '\0' '\n' \
      | B="$(basename "$config")" awk -F/ '$NF==ENVIRON["B"]{f=1}END{print f+0}')" \
      || die "bench-size: cannot list $base (fail closed)"
    if [ -n "$bl" ]; then
      bcfg="$(git -C "$root" show "${base}:${rel}")" || die "bench-size: cannot read $rel at $base (fail closed)"
      have_base=1
    elif [ "$hit" = 1 ]; then
      die "bench-size: $base has a $(basename "$config") at another path; $rel is not at $base; pass --config at the path the base uses, or land the move first (fail closed)"
    elif [ -n "$(git -C "$root" ls-files -- "$rel")" ]; then
      printf 'bench-size: SKIP base ratchet: %s is added by this change (absent at %s)\n' "$rel" "$base" >&2
    else
      die "bench-size: $rel is absent at $base and not tracked here (fail closed)"
    fi
  fi
  while IFS= read -r line || [ -n "$line" ]; do
    path="$(fld "$line" 1)"
    case "$path" in ''|'#'*) continue ;; esac
    files="$(fld "$line" 2)"; bytes="$(fld "$line" 3)"; day="$(fld "$line" 4)"; note="$(fld "$line" 5)"
    [[ "$files" =~ ^[0-9]+$ ]] && [[ "$bytes" =~ ^[0-9]+$ ]] \
      || die "bench-size: malformed counts for $path in $config (fail closed)"
    [[ "$day" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] && [ -n "$note" ] \
      || die "bench-size: row for $path needs a YYYY-MM-DD date and a note (fail closed)"
    rows=$((rows + 1))
    # baseline (first row) and ceiling (max) for this path, from the whole config
    # awk-v-ok: one config path, matched as a literal string
    read -r f2 b2 cf cb < <(awk -F'\t' -v p="$path" '$1==p && $0 !~ /^#/ {if(!n){bf=$2;bb=$3}; n=1; if($2+0>mf)mf=$2+0; if($3+0>mb)mb=$3+0} END{print bf, bb, mf+0, mb+0}' "$config")
    case " ${seen[*]-} " in
      *" $path "*)
        # a dated acknowledgement may only raise the ceiling, never lower it below the baseline
        if [ "$files" -lt "$f2" ] || [ "$bytes" -lt "$b2" ]; then
          printf 'BENCH SIZE FAIL: acknowledgement row for %s (%s / %s) is below the baseline (%s / %s)\n' \
            "$path" "$files" "$bytes" "$f2" "$b2" >&2
          bad=1
        fi
        continue ;;
    esac
    seen+=("$path")
    if [ "$have_base" -eq 1 ]; then
      # the baseline row may not rise vs the base ref's copy
      # awk-v-ok: one config path, matched as a literal string
      line="$(awk -F'\t' -v p="$path" '$1==p && $0 !~ /^#/ {print $2 "\t" $3; exit}' <<<"$bcfg")"
      if [ -z "$line" ]; then
        printf 'bench-size: SKIP base ratchet for %s: no row at %s (new path)\n' "$path" "$base" >&2
      else
        f2="$(fld "$line" 1)"; b2="$(fld "$line" 2)"
        [[ "$f2" =~ ^[0-9]+$ ]] && [[ "$b2" =~ ^[0-9]+$ ]] \
          || die "bench-size: base row for $path at $base has non-numeric counts (fail closed)"
        if [ "$files" -gt "$f2" ] || [ "$bytes" -gt "$b2" ]; then
          printf 'BENCH SIZE FAIL: baseline row for %s rose (%s / %s) vs %s (%s / %s); add a dated acknowledgement row instead\n' \
            "$path" "$files" "$bytes" "$base" "$f2" "$b2" >&2
          bad=1
        fi
      fi
    fi
    nf="$(git -C "$root" ls-files -s -- "$path" | wc -l | tr -d '[:space:]')"
    nb="$(git -C "$root" ls-files -s -- "$path" | awk '{print $2}' | git -C "$root" cat-file --batch-check='%(objectsize)' | awk '{s+=$1} END{print s+0}')"
    if [ "$nf" -gt "$cf" ] || [ "$nb" -gt "$cb" ]; then
      printf 'BENCH SIZE FAIL: %s has %s files / %s bytes, ceiling %s / %s; remove files or add a dated acknowledgement row to %s\n' \
        "$path" "$nf" "$nb" "$cf" "$cb" "$config" >&2
      bad=1
    fi
  done < "$config"
  [ "$rows" -gt 0 ] || die "bench-size: config has no rows: $config (fail closed)"
  [ "$bad" -eq 0 ] || die "bench-size: tracked raw-output folder grew past its ceiling"
  printf 'bench-size: ok (%d path(s) within ceiling)\n' "${#seen[@]}"
}

[ "$#" -gt 0 ] || { usage; exit 2; }
subcmd="$1"; shift
case "$subcmd" in
  privacy) cmd_privacy "$@" ;;
  routing) cmd_routing "$@" ;;
  version) cmd_version "$@" ;;
  install) cmd_install "$@" ;;
  enumeration) cmd_enumeration "$@" ;;
  size) cmd_size "$@" ;;
  size-ratchet) cmd_size_ratchet "$@" ;;
  bench-size) cmd_bench_size "$@" ;;
  fragments) cmd_fragments "$@" ;;
  binaries) cmd_binaries "$@" ;;
  mustload) cmd_mustload "$@" ;;
  rules) cmd_rules "$@" ;;
  tests-wired) cmd_tests_wired "$@" ;;
  rails) cmd_rails "$@" ;;
  guard-registry) cmd_guard_registry "$@" ;;
  -h|--help) usage; exit 0 ;;
  *) printf 'ci-gates: unknown subcommand: %s\n' "$subcmd" >&2; usage; exit 2 ;;
esac
