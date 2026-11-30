### Added

Four doctrine lessons, each with a seeded eval, plus three small scripts with fixture tests for #2535, #2545 and #2554.

- Review doctrine: a patch that removes or filters data is reviewed by someone other than its author, who re-measures the claimed count on real data and reports collateral on correct items (#2535). Script: `claim_check.py`. Eval: `filter-patch-collateral-remeasure`.
- Audit doctrine: measurements run in a fresh worktree at the gated commit, or after a preflight that compares the installed lockfile snapshot with the committed one; rows without it say so in their scope limit (#2545). Script: `measure_preflight.py`. Eval: `audit-measure-fresh-checkout-preflight`.
- Delivery doctrine: in a sandbox with a read-only repo config, create branches with `--no-track`, push with an explicit refspec and assert HEAD before committing (#2554). Script: `branch_notrack.py`. Eval: `sandbox-branch-no-track-assert`.
- Comms doctrine: put each reply draft in the thread it answers and report destinations, not draft text (#2563). Eval: `reply-drafts-at-destination`.

Still open after this change:
- #2535: the duplicate-PR comparison and the one-pass check of doc numbers are prose only; the measure and kill-criterion items are not done.
- #2545: the rule that an audit row without a passing preflight carries a scope-limit note is prose only, with no gate.
- #2554: `branch_notrack.py` covers the locked-config case; the rest of the issue is not done.
- #2563: doctrine only; the issue stays open.

size-budget-raise: .claude/skills/agentic-delivery/references/verification-handback.md 62757→63490 one data-filtering patch review bullet
size-budget-raise: .claude/skills/agentic-delivery/references/worktree-isolation.md 16482→17298 one read-only-config branch bullet
size-budget-raise: .claude/skills/deep-code-review/references/parallel-audit.md 41150→42336 one fresh-checkout measurement paragraph
size-budget-raise: .claude/skills/communication-structure/references/artifact-templates.md 9443→9828 one reply-draft destination bullet
