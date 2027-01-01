- A review now points out a test that checks "a comes before b" by comparing two positions but never checks that `a` is there: with `a` missing, such a test still passes. It is a lead to check (rule `absent-passes`), for Python and JavaScript or TypeScript test files.

size-budget-raise: .claude/skills/deep-code-review/references/tool-hub.md 78587→78649 the line-leads row names the new test order check
