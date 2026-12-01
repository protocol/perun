### Added

Three doctrine lessons, each with a seeded eval, plus a wider secret rule in the board-post lint (#2602, #2553, #2556).

- Delivery doctrine: scratch work is one chain, `d=$(mktemp -d) && cd "$d" && ...`, never `;` after a `cd`, so a failed `mktemp` stops the step; read-only reviewers run repros only in that directory; before reusing a lane's worktree the orchestrator re-runs `lane_guard.py handback` and the default guard (#2602). Test: `scripts/test_doctrine_batch5.py` (throwaway repo only). Eval: `read-only-reviewer-scratch-repro-is-one-chain-not-semicolons`.
- Review doctrine: build pinned CPU sets from whole physical cores (`thread_siblings_list`) and check sibling-core load before blaming tests; the source evidence is a correlation and a same-commit whole-core rerun settles it (#2553). Eval: `cpu-pinned-job-slows-check-hyperthread-siblings-before-blaming-tests`.
- Review doctrine: a job producer writes a state record on accept and a terminal record on every exit path; a missing record is never `queued`; a waiter exits non-zero on `refused` or `lost` (#2556). Eval: `job-refused-before-spawn-must-write-terminal-record-not-read-as-queued`.
- `board_post.py` api-key rule now matches keys whose body has `-` or `_` segments (such as `sk-proj-...`) with a left boundary, so words like `task-...` stay clean (split out of #2513).

size-budget-raise: .claude/skills/agentic-delivery/references/verification-handback.md 63490→64645 reviewer scratch-repro paragraph
size-budget-raise: .claude/skills/deep-code-review/references/concurrency-shared-state.md 45041→46294 whole-core CPU pinning section
size-budget-raise: .claude/skills/deep-code-review/references/reliability-error-handling.md 47341→48991 terminal job record section
size-budget-raise: .claude/skills/deep-code-review/references/domain-e.md 2994→3143 CPU-pinning routing line
