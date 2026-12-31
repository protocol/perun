# Domain J checklist

Read this when domain J (Testing & evaluation) is applicable in Phase 2 — the coverage ledger marks it, or a DIFF quick-path touches it. Split from `domain-checklists.md`, whose preamble (the 🚩 convention and the language-grep pointer) applies here.

### J. Testing & evaluation → `references/testing-and-evals.md`
Match coverage to what the project does; skip inapplicable types rather than
writing theater. Conditional depth: `references/testing-ui.md` when the target
ships rendered UI or browser / E2E specs; `references/testing-ai-evals.md` when
it has model-dependent output; `references/testing-ml.md` when it trains or
serves a model or commits notebooks.
- **Unit / integration / e2e / regression / security / property-fuzz /
  snapshot-weight-pin / AI-evals / non-functional** — apply what fits.
- **Test the failure, not just the feature** (every guard/refusal path);
  **red-first** (watch it fail before it passes); **adversarially test the
  checker itself** and self-test gates against a planted defect so a check can't
  rot into a no-op; **skip loudly** over absent input (never green over unread
  input); **verify the served response, not the repo**; keep tests **hermetic**;
  **probe the real fixture before pinning an expected value**.
- **AI evals** for model-dependent output: a labeled golden set with an accuracy
  threshold that **gates prompt/model-version changes**; the harness's own
  scoring is pure + unit-tested; self-consistency ≠ precision.
- **A stand-in for an outside service returns only the fields that were asked for.** Rehearse whatever creates
  something outside twice; the second run creates nothing.
- **Read-then-write round-trip on a stateful backend.** For every path that reads
  existing state before writing it back (edit history, revision trail,
  append-only log, counter), the test double must round-trip: a write followed
  by a read returns what was written. A fake that answers every read with a
  fixed or empty result gives **zero coverage of read-modify-write logic no
  matter the coverage %** — the suite stays green while the real backend
  corrupts state (sibling failure mode to the interchangeable-backend gap in
  `references/testing-and-evals.md`, which is a missing field rather than a
  missing read). Cheap fix: make the fake stateful — an in-memory table keyed
  like the real schema — or run the scenario once against an ephemeral real
  instance of that backend instead of the fake. The same drift hits code that
  **post-processes streamed server HTML** (strips scripts, sanitizes, extracts
  fragments): a hand-written, fully rendered page is a drifted double. In the case
  seen (React streaming SSR), content in a late-resolving Suspense boundary arrived
  in a hidden segment that only an inline script moved into view, so removing the
  scripts left it hidden under HTTP 200 and no stubbed test could see it. Keep one
  fixture captured from a real streamed render with a late-resolving boundary,
  re-captured on framework upgrades (the markers are framework internals), and
  assert what a reader sees: no hidden ancestor, non-empty visible text, never only
  status 200 or element presence. If scripts must be removed, first do what they
  would have done (move each hidden segment into its slot, drop that boundary's
  fallback); dropping `hidden` alone is a stopgap that misplaces content and leaves
  a non-empty fallback visible. When every test stubs the upstream page, the
  reviewer runs one real render. Limits: seen once, on one framework and one route;
  other streaming renderers use other markers and were not checked.
- 🚩 tests that assert nothing, trivial mocks, no test for the reported bug,
  hidden `skip`/`xfail`, coverage gamed, an AI feature with only mocked tests,
  **a stateful-backend fake that returns a constant/empty read regardless of
  prior writes**, **a test that writes a real tracked/shared data path instead
  of a temp dir — especially when cleanup lives only in `finally`/`try` that
  `process.exit` / SIGINT / overlapping runs can skip** (depth:
  `references/testing-and-evals.md`).
