#!/usr/bin/env bash
# Review questions about saves that depend on what was read.
# Each question stays in the file a diff reader meets and keeps its eval case.
set -eu
R=.claude/skills/deep-code-review
q() { # <file> <phrase> <eval id>
  tr -s ' \n' '  ' < "$R/references/$1" | grep -qF -- "$2" || { echo "FAIL $3: question missing in $1"; exit 1; }
  grep -qF -- "\"id\": \"$3\"" "$R/evals/evals.json" || { echo "FAIL $3: eval case missing"; exit 1; }
}
q domain-a.md 'check every save of that text' shortened-read-saved-back
q domain-a.md 'how old is that value when the write lands?' write-depends-on-old-value
echo "PASS: 2 review questions pinned"
