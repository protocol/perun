### Added

- `domain-k.md` says a diff that touches pipeline tooling is reviewed under the copy the real run executes (often the base branch's pinned one), and a diff that spawns or re-invokes a lock-taking tool is tested with the lock held, with the non-reentrant runner-lock hang as the example. One eval.
- `merge-queue-worktrees.md` (one-action ask) says a line a human pastes stays shorter than the terminal width, since a wrapped paste can break after a `>` redirect; a longer command goes into a `bash -n` checked script shown in full in the same message, and the human gets one short `bash <path>` line. One eval.

size-budget-raise: .claude/skills/deep-code-review/references/domain-k.md 5674→6335 one pipeline-tooling bullet with the lock-held example
size-budget-raise: .claude/skills/agentic-delivery/references/merge-queue-worktrees.md 49228→49609 short pasted-line rule
