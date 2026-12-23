#!/usr/bin/env bash
# Restore the raw benchmark runs (docs/bench) from tag v1.697.0 into this checkout, as untracked files.
# Existing files are never overwritten and the real git index is not touched. Stops if the tag's
# docs/bench tree differs from the recorded one, and exits 1 naming any untracked file that is missing
# or differs from the tag (for example one cut off by a kill). What it restores (a whole folder when nothing in it
# is tracked, else the single file) goes into .git/info/exclude; a new bench file elsewhere stays visible.
# ponytail: a new file inside a folder that was excluded whole is ignored; add it with `git add -f`.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
tag=v1.697.0
tree=cc75de0fc6ac2479907276356064048ba991ec7a # docs/bench at that tag
if ! git rev-parse -q --verify "refs/tags/$tag" >/dev/null; then
  depth="" # --depth on a complete clone would make it shallow
  [ "$(git rev-parse --is-shallow-repository)" != true ] || depth=--depth=1
  git fetch -q ${depth:+"$depth"} origin "refs/tags/$tag:refs/tags/$tag"
fi
got="$(git rev-parse "$tag:docs/bench")"
[ "$got" = "$tree" ] || { echo "fetch-bench: docs/bench at $tag is $got, which differs from the recorded tree $tree; nothing restored" >&2; exit 1; }
tmp="$(mktemp -d "${TMPDIR:-/tmp}/fetch-bench.XXXXXX")"
trap 'rm -rf "${tmp:?}"' EXIT
GIT_INDEX_FILE="$tmp/index" git read-tree --prefix=docs/bench/ "$tag:docs/bench"
# Both lists come from git, not from the disk, so a run after an interrupted one excludes the same paths.
git -c core.quotePath=false ls-files docs/bench >"$tmp/tracked"
GIT_INDEX_FILE="$tmp/index" git -c core.quotePath=false ls-files >"$tmp/tag"
GIT_INDEX_FILE="$tmp/index" git checkout-index -a -q || true # non-zero only reports files already present
exclude="$(git rev-parse --git-path info/exclude)"
mkdir -p "$(dirname "$exclude")"
awk 'FILENAME == ARGV[1] { tracked[$0]; n = split($0, p, "/"); d = p[1]
    for (i = 2; i < n; i++) { d = d "/" p[i]; have[d] }
    next }
  !($0 in tracked) { n = split($0, p, "/"); d = p[1]; line = $0
    for (i = 2; i < n; i++) { d = d "/" p[i]; if (!(d in have)) { line = d "/"; break } }
    gsub(/[[*?\\]/, "\\\\&", line); print "/" line }' "$tmp/tracked" "$tmp/tag" | sort -u >"$tmp/new"
touch "$exclude"
cp "$exclude" "$tmp/had"
{ grep -vxF -f "$tmp/had" "$tmp/new" || [ $? = 1 ]; } >"$tmp/add" # only lines not there yet
[ -z "$(tail -c1 "$exclude")" ] || echo >>"$exclude"
cat "$tmp/add" >>"$exclude"
# A killed checkout leaves a cut-off file that the next run keeps, so compare the content with the tag.
GIT_INDEX_FILE="$tmp/index" git -c core.quotePath=false ls-files --modified >"$tmp/differ" # includes deleted
{ grep -vxF -f "$tmp/tracked" "$tmp/differ" || [ $? = 1 ]; } >"$tmp/bad" # tracked files may differ
if [ -s "$tmp/bad" ]; then
  echo "fetch-bench: $(wc -l <"$tmp/bad" | tr -d '[:space:]') files missing or different from $tag; delete them and run again" >&2
  head -n 20 "$tmp/bad" >&2
  exit 1
fi
echo "fetch-bench: docs/bench restored from $tag"
