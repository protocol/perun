# UX and product audit mode

Read this when the user asks for a UX, UI or product audit of an app or flow (not a code diff). It sets the order,
the lenses and the report; the depth stays in the files each lens names.

## Order

1. **List the surfaces and the main tasks** (who does what, on which screens). This list is the coverage denominator.
2. **Smoke pass first**, on the running app at a phone and a desktop width: scroll jumps, lost focus, broken
   layout. Report a blocker found here at once; do not hold it for the full report.
3. **Walk each main task** end to end, every data state (`product-ux-quality.md`), and read the screenshots
   (`ux-sweep.md`).
4. **Run the six lenses**, then rank.

## Lenses

| Lens | Question | Depth |
|---|---|---|
| Heuristics | Which named usability heuristic does the screen break, and what does the user do wrong because of it? | `product-ux-quality.md`, `ux-interaction.md` |
| Accessibility | Can the task be done by keyboard and screen reader, without colour, with reduced motion? | `frontend-a11y.md` |
| Flows | How many steps, where are dead ends, what is lost on back, reload or error? | `ux-states.md`, `ux-writes.md` |
| Copy | Do labels, errors and empty states say what happened and what to do next, in the user's words? | `product-ux-quality.md` |
| Instrumentation | Is each step of each main task measured, so a drop-off is visible? Can the claimed outcome be computed? | `product-impact.md` |
| Design system | Which values and components bypass the shared tokens and components? | `ux-components.md`, `ux-gates.md` |

## Findings and report

- **Evidence per finding:** the screen and the step that shows it, plus a screenshot, a recorded value or
  `file:line`. No evidence, no finding. A preference with no user consequence is not a finding.
- **Priority** by user harm times how many tasks or users meet it: P1 blocks a main task or locks users out,
  P2 causes errors or rework, P3 is polish (in the review report: P1 = High, P2 = Medium, P3 = Low). Order the report by priority, not by lens.
- **Report:** verdict first, then findings (surface, evidence, user consequence, smallest fix), then a coverage
  line per lens and surface. Anything not run or not seen (no running app, no real device, no assistive
  technology, no analytics access) is listed as NOT CHECKED, never as passing.
