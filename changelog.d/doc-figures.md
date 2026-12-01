### Added

A doc-patch figure check and a per-wave review measure for #2535.

- `communication-structure/scripts/doc_figures.py --base <base> --source <file>` checks the figures on a doc patch's added lines against the source files and the removed lines of every file in the patch, so a moved figure is not a new claim. Code spans, URLs, `#<n>` refs, dotted versions and size-budget markers are not counted as figures; generated files are skipped. Calibrated on the two merged docs-rewrite commits: 0 hits on both. Eval: `doc-patch-figure-vs-measurement`.
- The board's rendered state gains a `Review yield` line: how many of the last 20 REVIEW posts changed the patch.

Still open after this change:
- #2535: no kill-criterion or threshold on the review yield; the duplicate-PR comparison remains prose only.

size-budget-raise: .claude/skills/agentic-delivery/references/verification-handback.md 64755→64982 doc-patch pass and review-yield sentence
size-budget-raise: .claude/skills/communication-structure/SKILL.md 7540→7617 name the doc-patch script
size-budget-raise: .claude/skills/INDEX.md 19953→19989 regenerated entry index lists the new script
