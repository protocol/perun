#!/usr/bin/env bash
# land-release.sh [--regen] — stamp a release at merge time so parallel lanes never collide on a version.
#
# Lanes do NOT bump. A lane adds changelog.d/<slug>.md (the body that goes under the release heading,
# e.g. "### Added" + bullets) and commits no generated artifact (INDEX.md and INDEX-scripts.md files incl. docs/INDEX.md, SHA256SUMS, size-budgets.tsv
# rows): committing them makes any two lanes conflict. CI rebuilds them for an unlanded tree with
# `scripts/regen-unlanded.sh` (which calls `--regen`); the land commit below carries them, checked byte-for-byte.
#
# Land mode (no flag), run on the lane branch at merge time, serialized by a lock under the git common
# dir (shared by every worktree): merges origin/main (generated-file conflicts are resolved by
# regenerating; any other conflict aborts), takes the next minor version from main's VERSION, stamps the
# lockstep set (3 VERSION files, 3 SKILL.md metadata.version, the Claude and Codex plugin.json, gemini-extension.json), folds every fragment into
# CHANGELOG.md under a new heading, deletes the fragments, regenerates, and makes one commit. Push/merge
# is the caller's. A lane that lands second just re-runs this: no rebump by hand, no force-push.
#
# size-budgets.tsv rows are rewritten to current sizes; a raise still needs the `size-budget-raise:`
# marker in the fragment (enforced by `ci-gates.sh size-ratchet`). Land refuses a fragment that
# `ci-gates.sh fragments` rejects (a malformed marker, a `## ` heading): the check .githooks/pre-commit runs on staged fragments.
# The version's part starts with real_misses.py's reported misses fixed (or a "not checked" line) and ends with a "not run" line for the hidden cases when a skill changed.
# `land-release.sh tag` (run AFTER the release commit is on origin/main): creates and pushes annotated tag vX.Y.Z
# on the commit that introduced that VERSION on origin/main; refuses if origin/main is not at that version;
# an existing local tag is skipped with a message. Land itself never tags.
# `publish` ends with one warning line when branches on the remote have no open pull request (never fails the run).
# It also lists open issues without a milestone (never fails the run).
# `land-release.sh publish` = `tag` plus a GitHub release (gh release create --verify-tag --latest) whose notes are the
# CHANGELOG section for the version (see release_notes), then what versions without a page of their own ask of users
# (see skipped_notes), plus a link to the full CHANGELOG. No-op (exit 0) unless origin/main is at this
# checkout's version, or when policy `release_every` (.perun/policy.json, default 1) = N and the minor is not a
# multiple of N. Idempotent: an existing release only gets its notes updated. Never moves a tag: a local or remote
# tag on another commit is refused. Env also: GH (gh), REPO_URL (changelog link base; default from the remote).
# Env: REMOTE (origin), BASE_BRANCH (main), RELEASE_DATE (today). Exit 0 ok, 1 failure, 2 usage.
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REMOTE=${REMOTE:-origin} BASE_BRANCH=${BASE_BRANCH:-main}
mode=land
case "${1:-}" in "") ;; --regen) mode=regen ;; tag|publish) mode=$1 ;; *) echo "usage: land-release.sh [--regen|tag|publish]" >&2; exit 2 ;; esac
# public stamp commit / tag: refuse a personal identity (override: LAND_RELEASE_ANY_IDENTITY=1 for hermetic tests and forks)
if [ "$mode" != regen ] && [ -z "${LAND_RELEASE_ANY_IDENTITY:-}" ]; then
  for v in GIT_COMMITTER_IDENT GIT_AUTHOR_IDENT; do
    case "$(git var $v 2>/dev/null)" in *"<"*@users.noreply.github.com">"*) ;; *)
      echo "land-release: committer and author email must end in @users.noreply.github.com; set GIT_COMMITTER_NAME/GIT_COMMITTER_EMAIL and GIT_AUTHOR_NAME/GIT_AUTHOR_EMAIL or LAND_RELEASE_ANY_IDENTITY=1" >&2; exit 1 ;; esac
  done
fi

# stdin: one CHANGELOG version section; stdout: the text of the GitHub release. Internal `size-budget-raise:` lines are
# dropped and equal `### ` headings merged. Text before the first heading stays first and the hidden-cases
# line last; fenced code is left alone.
release_notes() {
  python3 -c '
import re
order = {"### Read this first": 0, "### Security": 1, "### Added": 2, "### Changed": 3, "### Fixed": 4}
groups, cur, fence, last = {"": [[]]}, "", "", []
for line in open(0, encoding="utf-8").read().split("\n"):
    m = re.match(r"\s*(`{3,}(?=[^`]*$)|~{3,})", line)
    if fence:
        if m and m[1].startswith(fence) and line.strip() == m[1]:
            fence = ""
    elif m:
        fence = m[1]
    elif re.match(r"size-budget-raise: \S+ \d", line):
        continue
    elif line.startswith("**Test on hidden cases:"):  # about the whole release, not the last fragment
        last.append(line)
        continue
    elif line.startswith("### "):
        cur = line.rstrip()
        groups.setdefault(cur, []).append([])
        continue
    groups[cur][-1].append(line)
blocks = []
for head in sorted(groups, key=lambda h: order.get(h, 5) if h else -1):
    body = ""
    for chunk in groups[head]:
        text = "\n".join(chunk).strip("\n")
        if text:  # a bullet continues the list; anything else needs its own paragraph
            body += (("\n" if re.match(r"[-*+] ", text) else "\n\n") if body else "") + text
    blocks.append("\n".join(filter(None, [head, body])))
with open(1, "w", encoding="utf-8") as out:  # closing reports a failed write (full disk)
    out.write("\n\n".join(filter(None, blocks + last)) + "\n")
'
}
# $1 = version, $2 = file with its release text, $3 = `git ls-remote --tags` lines; stdin: the CHANGELOG. Prints the
# "Read this first" and "Security" parts of every version between the newest older release tag and $1 (those have no
# release page), newest first. A sentence already on the page is left out, and so is a whole version that a sentence
# of the page names together with "release page" (a hand-written bridge). Ends with the range of versions the page
# covers, since "no page" is judged by tags only. Prints nothing without an older tag.
skipped_notes() {
  python3 -c '
import re, sys
sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
def num(s):
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", s)
    return tuple(map(int, m.groups())) if m else None
lines_in = sys.stdin.read().split("\n")  # all of it first: an early exit would break the pipe feeding us
ver = num(sys.argv[1])
tags = [num(line.partition("refs/tags/v")[2]) for line in sys.argv[3].split("\n")]
old = max((t for t in tags if t and t < ver), default=None)
if not old:
    sys.exit()
wanted = ("Read this first", "Security")
found, v, head, fence = {}, None, None, False
for line in lines_in:
    mark = line.lstrip().startswith(("```", "~~~"))
    fenced, fence = fence or mark, fence != mark
    if not fenced and line.startswith("## "):
        m = re.match(r"## \[([^]]+)\]", line)
        v, head = num(m[1]) if m else None, None
    elif not fenced and line.startswith("### "):
        head = line[4:].rstrip()
    elif v and old < v < ver and head in wanted and not re.match(r"size-budget-raise: \S+ \d|\*\*Test on hidden cases:", line):
        found.setdefault(v, {}).setdefault(head, []).append((line, fenced))
def sentences(line):
    return re.split(r"(?<=[.!?]) +", line)
def key(s):  # short pieces ("e.g.") never count as a repeated sentence
    s = re.sub(r"^\s*[-*+] ", "", s).strip()
    return s if len(s) >= 20 else None
with open(sys.argv[2], encoding="utf-8") as page:
    own = [s for line in page.read().split("\n") for s in sentences(line)]
seen = {key(s) for s in own} - {None}
def bridged(v):  # the whole number: 1.9.0 is not found in 11.9.0 or 1.9.01
    n = r"(?<![\d.])%d\.%d\.%d(?!\.?\d)" % v
    return any("release page" in s and re.search(n, s) for s in own)
out = []
for v in sorted(found, reverse=True):
    if bridged(v):
        continue
    own += [s for lines in found[v].values() for line, _ in lines for s in sentences(line)]  # these stand on the page now and may name an older one
    for head in wanted:
        lines, body = found[v].get(head, []), []
        for i, (line, fenced) in enumerate(lines):
            if not fenced:
                parts = sentences(line)
                kept = [s for s in parts if key(s) not in seen]
                seen.update(k for k in map(key, parts) if k)
                wraps = i + 1 < len(lines) and lines[i + 1][0].startswith(" ")
                if len(kept) < len(parts) and (kept or not wraps):
                    if not kept:
                        continue
                    bullet = re.match(r"\s*[-*+] |", line)[0]
                    line = bullet + re.sub(r"^\s*[-*+] ", "", " ".join(kept))
            body.append(line)
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(body).strip("\n"))
        if text:
            out.append("#### %d.%d.%d: %s\n\n%s" % (*v, head, text))
if out:
    print("\n\n".join(["### Also from versions without a release page of their own"] + out) + "\n")
print("This page covers the versions after %d.%d.%d, up to %d.%d.%d." % (*old, *ver))
' "$@"
}
if [ "$mode" = tag ] || [ "$mode" = publish ]; then
  git fetch -q "$REMOTE" "$BASE_BRANCH"
  ver=$(git show "$REMOTE/$BASE_BRANCH:.claude/skills/deep-code-review/VERSION" | tr -d '[:space:]')
  if [ "$mode" = publish ]; then
    [ "$ver" = "$(tr -d '[:space:]' <.claude/skills/deep-code-review/VERSION)" ] \
      || { echo "land-release publish: $REMOTE/$BASE_BRANCH is at $ver, not this checkout; nothing to publish"; exit 0; }
    every=$(python3 .claude/skills/agentic-delivery/scripts/perun_policy.py get release_every) \
      || { echo "land-release publish: bad .perun/policy.json" >&2; exit 1; }
    [ $(( $(cut -d. -f2 <<<"$ver") % every )) -eq 0 ] \
      || { echo "land-release publish: release_every=$every, skipping $ver"; exit 0; }
  fi
  [ "$ver" = "$(tr -d '[:space:]' <.claude/skills/deep-code-review/VERSION)" ] \
    || { echo "land-release tag: $REMOTE/$BASE_BRANCH is at $ver, this checkout is not; merge the release first, then run tag" >&2; exit 1; }
  # signers come from the base branch, never the working tree (a tag commit could delete/edit the file)
  signers=
  sf=$(mktemp "${TMPDIR:-/tmp}/land-signers.XXXXXX"); trap 'rm -f "$sf"' EXIT
  if git cat-file -e "$REMOTE/$BASE_BRANCH:.claude/skills/agentic-delivery/release-signers" 2>/dev/null; then
    git show "$REMOTE/$BASE_BRANCH:.claude/skills/agentic-delivery/release-signers" >"$sf"; signers=$sf
  fi
  sha=$(git log -1 --format=%H "$REMOTE/$BASE_BRANCH" -S"$ver" -- .claude/skills/deep-code-review/VERSION)
  [ -n "$sha" ] || { echo "land-release tag: release commit for $ver not found on $REMOTE/$BASE_BRANCH" >&2; exit 1; }
  if git rev-parse -q --verify "refs/tags/v$ver" >/dev/null; then
    echo "land-release tag: v$ver already exists locally; skipping creation"
    [ "$(git rev-parse "v$ver^{commit}")" = "$sha" ] || { echo "land-release tag: local v$ver points elsewhere than $sha" >&2; exit 1; }
  else
    if [ -n "$signers" ]; then
      git tag -s "v$ver" -m "release $ver" "$sha" || { echo "land-release tag: signing v$ver failed (signers file on $REMOTE/$BASE_BRANCH, unsigned tags are refused)" >&2; git tag -d "v$ver" >/dev/null 2>&1; exit 1; }
    else
      git tag -a "v$ver" -m "release $ver" "$sha"
    fi
  fi
  # signed-tags policy: when the signers file exists, the tag (new or pre-existing) must verify before any push
  if [ -n "$signers" ]; then
    git -c gpg.format=ssh -c "gpg.ssh.allowedSignersFile=$signers" verify-tag "v$ver" >/dev/null 2>&1 \
      || { echo "land-release tag: v$ver is not signed by a key in $REMOTE/$BASE_BRANCH release-signers; refusing to push" >&2; exit 1; }
  fi
  rtag=$(git ls-remote "$REMOTE" "refs/tags/v$ver" "refs/tags/v$ver^{}" | tail -1 | cut -f1)
  if [ -z "$rtag" ]; then
    git push -q "$REMOTE" "refs/tags/v$ver"; echo "land-release tag: pushed v$ver"
  elif [ "$rtag" = "$sha" ]; then
    # with a signers file, the remote tag object must be the verified local one (an unsigned remote tag on the same commit is refused)
    if [ -n "$signers" ] && [ "$(git ls-remote "$REMOTE" "refs/tags/v$ver" | cut -f1)" != "$(git rev-parse "refs/tags/v$ver")" ]; then
      echo "land-release tag: $REMOTE v$ver is a different tag object than the verified local one; refusing (signers file present)" >&2; exit 1
    fi
    echo "land-release tag: v$ver already on $REMOTE"
  else
    echo "land-release tag: $REMOTE v$ver points at $rtag, not $sha; never moved" >&2; exit 1
  fi
  [ "$mode" = publish ] || exit 0
  notes=$(mktemp "${TMPDIR:-/tmp}/land-notes.XXXXXX"); trap 'rm -f "$notes" "$sf"' EXIT
  # awk-v-ok: $ver is a validated single-line VERSION scalar
  git show "$REMOTE/$BASE_BRANCH:CHANGELOG.md" | awk -v h="## [$ver]" 'index($0,h)==1{p=1;next} p&&/^## /{p=0} p' | release_notes >"$notes"
  grep -q '[^[:space:]]' "$notes" || { echo "land-release publish: no CHANGELOG section for $ver" >&2; exit 2; }
  tags=$(git ls-remote --tags --refs "$REMOTE" 'refs/tags/v*')
  extra=$(git show "$REMOTE/$BASE_BRANCH:CHANGELOG.md" | skipped_notes "$ver" "$notes" "$tags")
  [ -z "$extra" ] || printf '\n%s\n' "$extra" >>"$notes"
  # repo URL from the remote (ssh or https form, REPO_URL overrides); no link when it is not a web remote
  url=${REPO_URL:-$(git remote get-url "$REMOTE" | sed -E 's#^git@([^:]+):#https://\1/#; s#^ssh://git@([^/]+)/#https://\1/#; s#\.git$##')}
  case "$url" in https://*) printf '\nFull changelog: %s/blob/%s/CHANGELOG.md\n' "$url" "$BASE_BRANCH" >>"$notes" ;; esac
  if "${GH:-gh}" release view "v$ver" >/dev/null 2>&1; then
    "${GH:-gh}" release edit "v$ver" --notes-file "$notes"; echo "land-release publish: updated notes of v$ver"
  else
    "${GH:-gh}" release create "v$ver" --title "Perun v$ver" --notes-file "$notes" --verify-tag --latest
    echo "land-release publish: created release v$ver"
  fi
  # one warning line about leftover branches; the release is already out, so this never fails the run
  python3 scripts/perun_doctor.py --branches-warning --remote "$REMOTE" || echo "warning: branches without an open pull request NOT CHECKED"
  # open issues without a milestone, printed and never a failure
  if nomile=$("${GH:-gh}" issue list --state open --limit 1000 --search no:milestone --json number --jq '.[].number' 2>/dev/null); then
    echo "land-release publish: open issues without a milestone: $(paste -sd ' ' - <<<"${nomile:-none}")"
  else echo "land-release publish: issues without a milestone not checked (gh failed)"; fi
  exit 0
fi

GENERATED='SHA256SUMS|scripts/size-budgets.tsv|docs/INDEX\.md|docs/tool-coverage\.md|\.claude/skills/(.*/)?INDEX(-scripts)?\.md'
SKILLS="deep-code-review agentic-delivery idea-critic"

regen() {
  python3 scripts/skill_index.py >/dev/null   # first: the entry index's own size row below must see the regenerated file
  # Rewrite size rows in place (comments, order and the hand-kept README.md row survive): existing skill
  # rows and the generated entry index's row take the current size, rows of deleted files drop, new files append.
  git ls-files -co --exclude-standard .claude/skills | grep -E '(^|/)(SKILL\.md|references/[^/]*\.md)$|^\.claude/skills/((agentic-delivery|deep-code-review)/INDEX(-scripts)?|INDEX)\.md$' | LC_ALL=C sort |
    while IFS= read -r f; do printf '%s\t%s\n' "$f" "$(LC_ALL=C wc -c <"$f" | tr -d '[:space:]')"; done >sizes.new
  awk -F'\t' -v OFS='\t' 'NR==FNR{sz[$1]=$2; next}
    /^#/||/^$/{print; next}
    $1 in sz{print $1, sz[$1]; next}
    $1 !~ /^\.claude\/skills\//{print}' sizes.new scripts/size-budgets.tsv >scripts/size-budgets.new
  awk -F'\t' 'NR==FNR{have[$1]=1; next} !($1 in have)' scripts/size-budgets.new sizes.new >>scripts/size-budgets.new
  mv scripts/size-budgets.new scripts/size-budgets.tsv; rm sizes.new
  if [ -f docs/tool-coverage.md ]; then python3 scripts/tool_catalog.py; fi   # the tool coverage page; scripts/ci-tests.d/tool-catalog.sh checks it
  if [ -f docs/INDEX.md ]; then python3 .claude/skills/agentic-delivery/scripts/focus_kit.py docs-index --exclude bench >/dev/null; fi   # the docs map; scripts/ci-tests.d/focus-kit.sh checks it with the same flags
  bash scripts/write-checksums.sh >/dev/null   # pin LAST, after every skill-tree edit
}

if [ "$mode" = regen ]; then regen; exit 0; fi   # before the lock: a rebuild writes only its own worktree, so a land elsewhere never blocks a pre-push

LOCK="$(git rev-parse --git-common-dir)/land-release.lock"
mkdir "$LOCK" 2>/dev/null || { echo "land-release: lock held ($LOCK); another land is running" >&2; exit 1; }
trap 'rmdir "$LOCK"' EXIT

[ -z "$(git status --porcelain)" ] || { echo "land-release: dirty tree" >&2; exit 1; }
git fetch -q "$REMOTE" "$BASE_BRANCH"
lkg=$(python3 .claude/skills/agentic-delivery/scripts/perun_policy.py get lkg_gate 2>/dev/null || echo shadow)   # shadow|enforce|off
if [ "$lkg" != off ]; then   # origin/main must be the commit the full suite last passed on (lkg.py record, scripts/run-ci-tests.sh)
  rc=0; msg=$(python3 .claude/skills/agentic-delivery/scripts/lkg.py check "$(git rev-parse "$REMOTE/$BASE_BRANCH")" 2>&1) || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "land-release: lkg gate ($lkg): ${msg:-lkg.py failed}" >&2
    if [ "$lkg" = enforce ]; then [ "$rc" -eq 1 ] && exit 1; echo "land-release: lkg.py crashed (rc=$rc); refusing under enforce" >&2; exit 2; fi
  fi
fi

if ! git merge -q --no-edit "$REMOTE/$BASE_BRANCH" >/dev/null 2>&1; then
  conflicts=$(git diff --name-only --diff-filter=U)
  bad=$(printf '%s\n' "$conflicts" | grep -vE "^($GENERATED)$" || true)
  [ -z "$bad" ] || { git merge --abort; printf 'land-release: non-generated conflicts:\n%s\n' "$bad" >&2; exit 1; }
  for f in $conflicts; do git checkout -q --theirs -- "$f"; git add "$f"; done   # regenerated below
  git commit -q --no-edit
fi

shopt -s nullglob; frags=(changelog.d/*.md); shopt -u nullglob
[ "${#frags[@]}" -gt 0 ] || { echo "land-release: no changelog.d/*.md fragment; nothing to land" >&2; exit 1; }
bash scripts/ci-gates.sh fragments --config scripts/size-budgets.tsv changelog.d >/dev/null || exit 1

IFS=. read -r maj min _ <.claude/skills/deep-code-review/VERSION
ver="$maj.$((min + 1)).0"
for s in $SKILLS; do
  d=.claude/skills/$s
  echo "$ver" >"$d/VERSION"
  sed -E "s/^(  version: \")[0-9.]+(\")/\1$ver\2/" "$d/SKILL.md" >"$d/SKILL.md.new" && mv "$d/SKILL.md.new" "$d/SKILL.md"
done
for m in .claude-plugin/plugin.json .codex-plugin/plugin.json gemini-extension.json; do   # host manifests, one version
  sed -E "s/^(  \"version\": \")[0-9.]+(\")/\1$ver\2/" "$m" >p.new && mv p.new "$m"
done

base=$(git log -1 --format=%H -- .claude/skills/deep-code-review/VERSION)
{ printf '## [%s] — %s\n\n' "$ver" "${RELEASE_DATE:-$(date +%F)}"
  python3 scripts/real_misses.py "$ver" "$base" || printf '**Real misses fixed: not checked for this version.**\n\n'
  for f in "${frags[@]}"; do cat "$f"; echo; done
  git diff --quiet "$base" HEAD -- .claude/skills || printf '**Test on hidden cases: not run for this version.** Results so far: [Does it work?](https://github.com/protocol/perun/blob/v%s/README.md#does-it-work)\n\n' "$ver"
} >release.new
awk 'NR==FNR{r=r $0 "\n"; next} !d && /^## /{printf "%s", r; d=1} {print}' release.new CHANGELOG.md >CHANGELOG.new
mv CHANGELOG.new CHANGELOG.md; rm release.new
git rm -q "${frags[@]}"
regen
git add -A CHANGELOG.md .claude-plugin .codex-plugin gemini-extension.json .claude/skills SHA256SUMS scripts/size-budgets.tsv docs/INDEX.md docs/tool-coverage.md
git commit -q -m "release: $ver (stamped at land time)"
echo "land-release: $ver"
