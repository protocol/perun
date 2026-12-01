### Fixed

- A decision that raises, or holds above the written rule, a score, gate, metric or limit that grades its own decider now goes to the operator: council seats and the twin answer `self_scoring` (`raises`, `holds`, `neither`) against the written rule, any `raises` or `holds` turns REVISE into PASS_TO_USER, and `--delegated` never rewrites it. The decision gate lists self-scoring as hard-gated (#2629). Test: `test_veche_self_scoring.py`. Eval: `veche-self-scoring-asks-operator`.

size-budget-raise: .claude/skills/idea-critic/references/council.md 11585→12091 self_scoring practice row
