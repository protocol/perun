#!/usr/bin/env bash
# A "once" claim in a request text needs the line that ensures it.
# Each question stays in the file a diff reader meets and keeps its eval case.
set -eu
R=.claude/skills/deep-code-review
q() { # <file> <phrase> <eval id>
  tr -s ' \n' '  ' < "$R/references/$1" | grep -qF -- "$2" || { echo "FAIL $3: question missing in $1"; exit 1; }
  grep -qF -- "\"id\": \"$3\"" "$R/evals/evals.json" || { echo "FAIL $3: eval case missing"; exit 1; }
}
q method-diff.md '"once" or "at start"? Name the line that ensures it' once-claim-needs-a-line
echo "PASS: 1 review questions pinned"
