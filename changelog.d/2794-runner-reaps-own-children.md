- Teardown guidance now tells code that launches helpers to wait for each one to exit before the next blocking step; an `orphans=0` scan does not show a live runner's uncollected children (#2794).
size-budget-raise: .claude/skills/agentic-delivery/references/operating-discipline.md 11810→12473 runner-reaps-own-children
