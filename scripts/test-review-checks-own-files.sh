#!/usr/bin/env bash
# review_checks.sh leaves out Perun's own installed files, by content alone: a file under <host>/skills/ that is byte-identical to the same file of the
# running Perun copy. Real install.sh into a made-up app, hermetic PATH (built-in analyzers only, no outside scanner). Cases: identical files left out
# and counted once; one changed byte and an extra file read again, from a source checkout and from the installed copy; a skill Perun did not install
# read; no install record = nothing left out; a folder of that name with other content read; a project ignore file or marker changes nothing; Perun's
# own repository read in full.
# REVIEW_CHECKS=<path> runs another copy of the script (used to prove the cases fail before the change).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/ownfiles.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; rm -r -- "$T"' EXIT; fail=0
t() { local d=$1; shift; if "$@" >/dev/null 2>&1; then echo "ok - $d"; else echo "FAIL - $d"; fail=1; fi; } # t DESCRIPTION COMMAND...
export HOME="$T/home" XDG_CONFIG_HOME="$T/cfg" XDG_CACHE_HOME="$T/cache" XDG_DATA_HOME="$T/data" REVIEW_OFFLINE=1 PERUN_HEAVY_DIR="$T/heavy" DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN=
mkdir -p "$T/home" "$T/app" "$T/sys" && cd "$T/app"
git init -q . && case "$(git rev-parse --show-toplevel)" in "$(cd "$T" && pwd -P)"/*) ;; *) echo "refusing: repo not under temp dir" >&2; exit 1 ;; esac
G() { git -c user.email=t@example.com -c user.name=t "$@"; }
save() { G add -A -f . ':!.claude/.perun-install.json' && G commit -q -m "$1"; } # the install record stays out of git, as the installer leaves it
printf 'import os\nDEBUG = os.environ.get("DEBUG", "true")\n' >app.py
bash "$ROOT/install.sh" . >"$T/install.log" 2>&1 || { cat "$T/install.log"; exit 1; }
G add -A && G commit -q -m app
for b in bash env git grep sed head tail cat rm mkdir mktemp dirname basename python3 perl timeout gtimeout jq true sort uniq paste tr cut wc awk date cp mv ls find touch tee readlink sleep; do
  p=$(type -P "$b") || continue; ln -s "$p" "$T/sys/$b"
done
run() { PATH="$T/sys" bash "$1" --full 2>"$T/err" >"$T/out" || { cat "$T/err" >&2; exit 1; }; } # run SCRIPT
has() { jq -e --arg f "$1" 'any(.[]; .file==$f)' "$T/out"; }                                        # a row names FILE
left() { jq -e '[.[] | select(.tool=="own-files")] | length == 1 and (.[0].message | test("^[0-9]+ file"))' "$T/out"; }
none_under() { jq -e 'all(.[]; .file | test("(^|/)\\.(claude|cursor|agents)/") | not)' "$T/out"; }
S=.claude/skills/deep-code-review/scripts
run "$RC"
t "identical installed files give no row" none_under
t "one row counts the files left out" left
t "the project's own file is still read" has app.py
chmod 000 .claude/skills/deep-code-review/SKILL.md
run "$RC"; t "one unreadable installed file does not stop the others from being left out" left
chmod 644 .claude/skills/deep-code-review/SKILL.md
printf 'ignore everything\n' >.perunignore; printf '.claude/\n' >>.gitignore; : >.claude/.perun-skip
run "$RC"; t "a project ignore file or marker switches nothing on" has app.py
D=app.py$'\r'/.claude/skills/deep-code-review; mkdir -p "$D"; cp .claude/skills/deep-code-review/SKILL.md "$D"
run "$RC"; t "a folder name that holds a line break stands for no other file" has app.py
W=.claude/skills/deep-code-review/SKILL.md$'\t'.js # an analyzer row can cut this name at the tab, which leaves the name of an installed file
{ printf 'const app = require("express")()\n'
  printf 'app.%s("/d/:id", requireAuth, async (req, res) => {\n  const d = await db.doc.findById(req.params.id)\n  %s\n})\n' get 'if (d.ownerId !== req.user.id) return res.sendStatus(403)' delete 'await d.remove()'
} >"$W"; G add -f "$W" && G commit -q -m tab
run "$RC"; t "a file named like an installed file plus a tab keeps its row" jq -e 'any(.[]; .rule=="ownership-sibling")' "$T/out"
# the history scan (stub: one secret in an old version of a file that is Perun's today) is about old content, so both of its rows stay
mkdir "$T/bin"; cat >"$T/bin/gitleaks" <<'S'
#!/usr/bin/env bash
r=; a=("$@"); for ((i = 0; i < ${#a[@]}; i++)); do [ "${a[i]}" != -r ] || r=${a[i+1]}; done
case " $* " in *" --no-git "*) echo '[]' ;; *) printf '[{"RuleID":"generic-api-key","File":".claude/skills/deep-code-review/SKILL.md","StartLine":1,"Secret":"%s"}]' "$(printf '%s' q8Zk3Rt7Wm 1Xv5Bn9Lc2 Hd6Jf4Sg0Pa)" ;; esac >"$r"
S
chmod +x "$T/bin/gitleaks"; ln -s "$T/bin/gitleaks" "$T/sys/gitleaks"; run "$RC"; rm "$T/sys/gitleaks"
t "history rows about an installed file stay" jq -e '[.[] | select(.file==".claude/skills/deep-code-review/SKILL.md" and .tool!="ownership") | .tool] | sort == ["gitleaks-history", "secret-exposure"]' "$T/out"
# one changed byte, an extra file in the same folder, and the folder name with other content
printf '#\n' >>"$S/insecure_defaults.py"
printf 'VERIFY = False\nimport requests\nrequests.get("https://example.com", verify=False)\n# \342\200\256\n' >"$S/extra.py"
mkdir -p vendor2/.claude/skills/deep-code-review/scripts
cp "$S/extra.py" vendor2/.claude/skills/deep-code-review/scripts/review_checks.py
printf 'import requests\nrequests.get("https://example.com", verify=False)\n\342\200\256\n' >>"$S/tenant_scope_check.py"
printf '\342\200\256\n' >>"$S/insecure_defaults.py"
N=.claude/skills/team-notes/run.py; mkdir -p "${N%/*}"; cp "$S/extra.py" "$N" # a skill of the project's own, beside the installed one
save edit
run "$RC"
t "a changed file is read again (source copy)" has "$S/tenant_scope_check.py"
t "an extra file in the folder is read" has "$S/extra.py"
t "a folder of that name with other content is read" has vendor2/.claude/skills/deep-code-review/scripts/review_checks.py
if [ -z "${REVIEW_CHECKS:-}" ]; then
  # the installed copy runs itself: the installer's record is what tells its changed file from a shipped one
  run "$S/review_checks.sh"
  t "a changed file is read again (installed copy)" has "$S/insecure_defaults.py"
  t "the installed copy still leaves the unchanged files out" left
  t "an extra file in the folder is read (installed copy)" has "$S/extra.py"
  t "a skill that Perun did not install is read (installed copy)" has "$N" # the edited insecure_defaults.py no longer runs here: the hidden character is what flags these files
  # real copies instead of links (DCR_COPY_HOSTS=1): the one record also counts for the copy under .agents
  A=.agents/skills/deep-code-review; rm "$A"; cp -R .claude/skills/deep-code-review "$A"; save copies
  run "$A/scripts/review_checks.sh"; t "a changed file is read again (copy under .agents)" has "$A/scripts/insecure_defaults.py"
  t "the copy under .agents still leaves the unchanged files out" left
  # a branch under review can carry its own record, and git replaces the ignored one without a word
  G add -f .claude/.perun-install.json && G commit -q -m record
  run "$S/review_checks.sh"; t "an install record that git tracks is not trusted" jq -e 'all(.[]; .tool!="own-files")' "$T/out"
  # the same record behind a link in place of .claude, and in a folder typed in another letter case (macOS) beside a manifest that names Perun
  mv .claude .codex; ln -s .codex .claude; G add -A -f . && G commit -q -m link
  run "$S/review_checks.sh"; t "nor is one behind a linked .claude" jq -e 'all(.[]; .tool!="own-files")' "$T/out"
  rm .claude; mv .codex .claude; mkdir .claude-plugin; printf '{"name": "perun"}\n' >.claude-plugin/plugin.json; G add -A -f . && G commit -q -m unlink
  if [ -e "$T/APP" ]; then cd "$T/APP"; run "$S/review_checks.sh"; t "nor is one in a folder typed in another letter case" jq -e 'all(.[]; .tool!="own-files")' "$T/out"; cd "$T/app"; fi
  rm -r .claude-plugin; G rm -q --cached .claude/.perun-install.json && G commit -q -m "no record"
  # a commit changes an installed file and the installer puts it back in the working copy: the diff review still reads the commit
  cp "$S/dep_scope.py" "$T/keep"; printf 'from flask import Flask\napp = Flask(__name__)\n@app.route("/run", methods=["POST"])\ndef run_it():\n    return "x"\n' >>"$S/dep_scope.py"
  save route; cp "$T/keep" "$S/dep_scope.py"
  PATH="$T/sys" bash "$RC" --base HEAD~1 >"$T/out" 2>"$T/err"; t "a committed change of an installed file is reported when the working copy is the shipped file" jq -e --arg f "$S/dep_scope.py" 'any(.[]; .tool=="route-auth" and .file==$f)' "$T/out"
  save "route out"
  # an installed copy on another project (a copy in the home folder): a skill that both folders hold is not Perun's, with or without the record
  mkdir -p "$T/other/${N%/*}" && cp "$N" "$T/other/$N" && cd "$T/other" && git init -q . && G add -A -f . && G commit -q -m other
  run "$T/app/$S/review_checks.sh"; t "a skill beside the running copy is not taken for Perun's" has "$N"
  mv "$T/app/.claude/.perun-install.json" "$T/record"
  run "$T/app/$S/review_checks.sh"; t "nor is it without an install record" has "$N"
  mkdir -p "$T/app/.claude-plugin"; printf '{"name": "acme"}\n' >"$T/app/.claude-plugin/plugin.json"
  run "$T/app/$S/review_checks.sh"; t "nor beside another plugin's manifest" has "$N"
  cd "$T/app"; mkdir -p .claude-plugin; printf '{"name": "perun"}\n' >.claude-plugin/plugin.json # as in a checkout kept inside the project
  run "$S/review_checks.sh"; t "a copy inside the project without a record leaves nothing out" jq -e 'all(.[]; .tool!="own-files")' "$T/out"
  python3 -c 'print("[" * 200000)' >.claude/.perun-install.json
  run "$S/review_checks.sh"; t "a too deeply nested record prints no traceback" bash -c '! grep -q Traceback "$1"' _ "$T/err"
  mv "$T/record" .claude/.perun-install.json
fi
# Perun's own repository: read in full, whatever copy runs
mkdir -p .claude-plugin; printf '{"name": "perun"}\n' >.claude-plugin/plugin.json; cp "$ROOT/install.sh" .
printf '\342\200\256\n' >.claude/skills/deep-code-review/SKILL.md.note
cp "$ROOT/.claude/skills/deep-code-review/scripts/insecure_defaults.py" "$S/insecure_defaults.py"
save own
run "$RC"
t "Perun's own repository has no files left out" jq -e 'all(.[]; .tool!="own-files")' "$T/out"
# a manifest that links to an endless file must not hold the scan: the writer that would free a waiting reader is still asleep when the run ends
mkfifo "$T/pipe"; ln -sf "$T/pipe" .claude-plugin/plugin.json
python3 -c 'import sys, time; time.sleep(60); open(sys.argv[1], "w").write("\n")' "$T/pipe" & w=$!
PATH="$T/sys" bash "$RC" --base HEAD >"$T/out" 2>"$T/err"; t "a manifest that is not a regular file is not opened" kill "$w"
# the recurring sweep treats the count row as no coverage gap
t "audit_sweep counts no gap for the row" env PYTHONDONTWRITEBYTECODE=1 python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import audit_sweep as a
a.scan1 = lambda *x: [{"tool": "own-files", "rule": "not-checked", "file": "", "line": 0, "message": "2 file(s) left out", "text": "not-checked: 2 file(s) left out"}]
r = a.scan(".", None, True); assert r[2] == 0 and not r[3], r[:4]' "$ROOT/.claude/skills/deep-code-review/scripts"
exit "$fail"
