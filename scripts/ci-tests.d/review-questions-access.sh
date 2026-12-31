#!/usr/bin/env bash
# Review questions about who reads a value and who writes it.
# Each question stays in the file a diff reader meets and keeps its eval case.
set -eu
R=.claude/skills/deep-code-review
q() { # <file> <phrase> <eval id>
  tr -s ' \n' '  ' < "$R/references/$1" | grep -qF -- "$2" || { echo "FAIL $3: question missing in $1"; exit 1; }
  grep -qF -- "\"id\": \"$3\"" "$R/evals/evals.json" || { echo "FAIL $3: eval case missing"; exit 1; }
}
q domain-b.md 'List every source of that content' wrong-reader-all-copies
q domain-b.md 'must hold on every way to the same thing' rule-on-every-way-to-the-thing
q domain-b.md 'who can write that file or table?' read-back-value-who-can-write
echo "PASS: 3 review questions pinned"
