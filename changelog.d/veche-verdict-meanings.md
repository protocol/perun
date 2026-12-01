### Fixed

- Veche now tells every seat, in the first-round and critique prompts, what `HOLD`, `REVISE` and `PASS_TO_USER` mean, matching the idea-critic `SKILL.md` Act line. A council that voted `HOLD` five of five while its option scores ranked the proposal first had used `HOLD` to mean "approve as stated" (#2494).
- A `HOLD` whose decision is an option other than do-nothing stays `HOLD`, and `verdict_basis` now notes that the seats voted `HOLD` yet scored that option above do-nothing, so the council should re-run if that option is the claim. No new record key.

size-budget-raise: .claude/skills/idea-critic/references/council.md 11439→11585 names the new verdict_basis note
