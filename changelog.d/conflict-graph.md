### Added

- `conflict_graph.py` (agentic-delivery) plans merge-train batches from the full pairwise conflict graph: it merges only pairs that share a changed file, prints every conflicting pair, suggests batches by greedy vertex cover, and chain-checks batch 1 as objects only, exiting non-zero if the chain stops. `merge_train.py` is unchanged (#2559).

size-budget-raise: .claude/skills/deep-code-review/references/merge-operations.md 80777→81108 two sentences routing to conflict_graph.py
size-budget-raise: .claude/skills/INDEX.md 20005→20079 derived index row for conflict_graph.py
size-budget-raise: .claude/skills/agentic-delivery/INDEX-scripts.md 19468→19571 derived index row for conflict_graph.py
