# Perun for leaders

**Bottom line:** Perun is a free checklist that makes an AI coding assistant review software the same careful way every time. On 89 and 22 known bugs it found no more than a plain "review this" request, at 1.9 and 1.3 times the cost ([larger test](bench/bench90-results.md), [newer test](../.claude/skills/deep-code-review/scripts/fixtures/bench-results.md)).

What helped was letting the assistant open the project's other files while it reviews a change: it then found 64% of 90 known bugs instead of 37%, and Perun's instructions on top found no more ([source](bench/bench90-results.md)). A small pilot will tell you whether it pays off for your team.

For a diff or pull request, Claude Code's `/code-review` found more known bugs (strict recall 0.818 against 0.591, 22 cases, 2026-12-07, [results](../.claude/skills/deep-code-review/scripts/fixtures/bench-results.md)).

First step: the [three-step pilot](#three-step-pilot). Questions: open an issue at https://github.com/protocol/perun/issues. Security reports: [SECURITY.md](../SECURITY.md). Unknown words: [glossary](#glossary).

## What Perun does

It is a set of plain-text instructions your engineers' AI assistant reads before reviewing a change. Every problem it reports names the exact file and line, ranks how serious it is, and says how to fix it. What it cannot confirm, it labels `unverified` instead of guessing. There is no server and no account. See the [sample report](example-review-report.md).

## What changes for a team

- Reviews follow one method instead of the assistant's mood that day. See the [made-up example](#the-story-one-change-five-steps).
- Each review costs more model usage ([how much](#measured-numbers)).
- Engineers still decide what to fix. Perun reports; it does not change code on its own.

## Measured numbers

A review of a whole repository in all areas has been neither timed nor priced. Each test below had one run per case and an AI model as judge (in the first only for alarms that matched no planted flaw); more tests: [evidence log](perun-vs-rivals.md), [open models](bench/xmodel2-summary.md) (no clear gain).

- **Security audit of a whole small project** (six practice projects, 6 November 2026): 150 of 156 planted flaws found, 6 false alarms, $0.65 per audit. No plain prompt ran beside it, and five earlier rounds missed the bar ([test](bench/g6-data-api/ledger.jsonl)).
- **Whole repositories** (46 cases, exploratory): Perun found 37 known flaws, a plain review 38, in a median 1.7 minutes against 1.3. Perun ran without opening its detailed checks ([test](perun-vs-rivals.md#h16-whole-repository-security-audit-blind-2026-12-23-exploratory-not-preregistered-not-a-win)).
- **Single changes, only the change visible** (89 bug fixes): Perun found 32.6% of the bugs against 36.0%, and 65.3% of its alarms were real against 61.8%. Both gaps may be chance. Cost per change $0.080 against $0.043 ([test](bench/bench90-results.md)).
- **Single changes, newer test** (22 bug fixes, only the change visible): 59.1% of the bugs each, and 82.4% of Perun's alarms were real against 61.9%, a measurable gain. Cost per change $0.047 against $0.035 ([test](../.claude/skills/deep-code-review/scripts/fixtures/bench-results.md)).
- **Time saved, money saved, customer count:** unmeasured. For your own estimate, compare (reviews per month) x (cost of a review in your pilot) with (the cost of one bug that reaches customers) x (the extra bugs your pilot finds).

## Risks and controls

- **An agent running commands on a machine.** Control: run it inside the operating-system sandbox where the tool offers one; per-tool status is in [host safety](host-safety.md). Some tools have none, so use a container or virtual machine for those.
- **Private data leaking into code, commits or reports.** Control: an opt-in [privacy hook](../.claude/skills/agentic-delivery/scripts/privacy_guard.py) checks the title and text of GitHub pull requests and issues against your banned-word list (`.banlist.txt` or `.banlist.local.txt`; with no list it does nothing) before they are sent; it does not scan code or commits. It is not in the review-only install; it comes with `--with-delivery` (or `--full`), which applies its settings snippet when `jq` is installed (without `jq` you merge it by hand).
- **Changes published without anyone looking.** Control: apart from the exceptions below, Perun does not push, merge or open requests by itself; a human does the last step. See the contribution rules in [SKILL.md](../.claude/skills/contribution/SKILL.md). First, `agentic-delivery`, if installed, honors a written [standing grant](../.claude/skills/agentic-delivery/SKILL.md) from the repository owner. Second, if your team commits the Perun copy of a `--with-delivery` or `--full` install, its [background update](../.claude/skills/agentic-delivery/references/host-enforcement.md#committed-perun-copy-stays-current-auto-update-pr) pushes a branch and opens a pull request without asking, and never merges it; `"auto_update_pr": "off"` in `.perun/policy.json` turns this off on that machine only (the file is hidden from git), so set it on each machine that ran the installer. Third, an [unattended run](../.claude/skills/agentic-delivery/references/unattended-operating-mode.md) that the owner starts may push its own feature branches, open pull requests and merge into an integration branch; a push to a shared branch or a merge into the default branch still needs a human or a standing grant. Separately, the opt-in [PR review workflow](for-fleets.md) posts automated findings before anyone has read them; it creates no pull request review and never merges.
- **Overconfidence.** Perun misses bugs ([how many](#limits)). Keep your normal human review.

## Three-step pilot

1. **Pick one team and one repository.** Have an engineer do the [script install](../README.md#other-hosts-and-installsh) (review only; the plugin brings every skill) and turn the sandbox on ([host safety](host-safety.md)).
2. **Review the whole repository once.** Ask for `run a deep code review FULL`, note its time and cost (Claude Code's `/usage` estimates both), and have people judge each finding.
3. **Compare on pull requests, then decide.** Run `/code-review` and `run a deep code review DIFF origin/main native` on the same changes; without `native`, Perun hands a small change over to `/code-review` and you would compare it with itself. Decide by a rule you set before the start. Cost tips: [token cost tips](token-cost-tips.md).

## The story: one change, five steps

A developer, Jane Smith at Acme Capital (a made-up company), asks her AI
assistant to add a discount-code field to a checkout page (see the [sample report](example-review-report.md)). The change is 200
lines. Here is the same afternoon without and with Perun. The example is
fictional; a sample report in the same format is
[`docs/example-review-report.md`](example-review-report.md).

| Step | Without Perun | With Perun |
|---|---|---|
| **1. Ask** | "Review this change." The assistant reads what it feels like reading. | Same words. The assistant first loads the Perun checklist and pins the exact version of the code it is reviewing, so the report is about one fixed thing. ([sample](example-review-report.md)) |
| **2. Look** | One free-form pass. Which areas get checked (security, data, cost, accessibility) depends on the day. | The assistant runs the build and tests first, then goes through every area that applies: correctness, security, data, performance and cost, reliability, tests, infrastructure, documentation, accessibility. ([sample](example-review-report.md)) |
| **3. Challenge** | The assistant says "looks good". Nobody tries to break it. | A separate adversarial pass tries to break the change on purpose, for example by sending a discount code that is negative or enormous. ([sample](example-review-report.md)) |
| **4. Report** | A friendly paragraph. Hard to tell what is certain and what is a hunch. | A list ranked from Blocker down to Nit. Each item has `file:line`, evidence and a fix. Anything unproven is marked `unverified`. A plain-language summary with a measured view is written for non-coders: each area is PASS, below target, FAIL or UNMEASURED, and the worst one sets the verdict. ([sample](example-review-report.md)) |
| **5. Deliver** | Jane fixes what she remembers. Her manager sees "reviewed: yes" and cannot tell how deep it went. | Jane fixes the ranked list top-down. Her manager reads the measured view (each area PASS, below target, FAIL or UNMEASURED) and sees what was checked, what was not, and what needs a decision. ([sample](example-review-report.md)) |

The point is not that the assistant becomes smarter. It stops skipping steps,
and a reader can tell what was and was not checked.

```mermaid
flowchart LR
    A["You: review this change"] --> B["Agent loads the Perun checklist"]
    B --> C["Pin the exact code version, run build and tests"]
    C --> D["Check each area: bugs, security, data, cost, tests, docs, accessibility"]
    D --> E["Adversarial pass: try to break it"]
    E --> F["Ranked report: file:line, evidence, fix, unverified marked"]
    F --> G["Fix top-down, then deliver"]
```

What one finding looks like (fictional, from
[`docs/example-review-report.md`](example-review-report.md)):

```
### F3 - High - CONFIRMED
Inbound webhook accepts unsigned body
- Evidence: routes/hooks.mjs:22 parses JSON; no signature check. (illustrative, unmeasured)
- Impact: forged events can change another customer's job queue.
- Fix: verify the signature; bind the account to the verified sender.
```

## What each person gets

| You are | You get | Where to look |
|---|---|---|
| **Engineer** | A repeatable review of a PR, a branch or a whole repo, with evidence per finding, in any language. | [Install](../README.md), [`SKILL.md`](../.claude/skills/deep-code-review/SKILL.md) |
| **Engineering manager** | A report ranked by severity and a measured view (each area PASS, below target, FAIL or UNMEASURED), so "reviewed" has a visible meaning. | [Example report](example-review-report.md) |
| **Security** | Checks against public web, AI-model and agent security guidance, with `unverified` marked rather than asserted. It complements scanners and human review; it does not replace them. | [`standards-index.md`](standards-index.md), [Limits](#limits) |
| **Finance** | No licence fee. The only spend is your assistant's model usage; your own cost depends on size and model. | [Measured numbers](#measured-numbers), [FAQ](#faq) |
| **Product and marketing** | A plain-language summary of risk and the decisions that need an owner, without reading code. Optional skills help test a positioning or a metric as hypotheses to check with real users. They never invent market data. | [Optional skills](../README.md#what-you-get) |
| **Running many agents at once** | Rules written as scripts that fail loudly: a cap on how long helpers may report back, proof that "done" means done. | [`docs/for-fleets.md`](for-fleets.md) |

## Limits

- **It misses bugs.** With Claude models Perun missed about 20 to 70% of known bugs, depending on the test ([tests](../README.md#does-it-work)); with three open models 80 to 93% ([30 cases](bench/xmodel2-summary.md)). On the 89-case benchmark one pass caught about 1 in 3 ([source](bench/bench90-results.md)). Treat a clean report as "no evidence of problems found", not "no problems".
- **It is not a replacement** for human review, tests, or a security scanner. It
  checks what an assistant can read; it cannot see production behaviour.
- **One corpus, one model family.** The main benchmark is held-out cases measured once each with one model family. Results are directional, and the intervals include zero. One case of 90 was excluded because a run returned no usable answer. ([source](bench/bench90-results.md))
- **Your code goes where your agent sends it.** Perun has no server of its own. Use
  an agent whose data handling you accept.
- **Quality follows the agent.** Weaker models follow the checklist less well.
- **Unverified means unverified.** Those findings are leads for a human to
  check, not facts.

## Glossary

- **Agent:** an AI assistant that can read files and run commands, for example
  Claude Code, Cursor, Codex, Copilot, Gemini or Aider.
- **Skill:** a text file of instructions an agent loads when a task matches.
- **Scope:** how much to review. `FILE` is one file, `DIFF` is a change since a
  branch, `FULL` is the whole repository.
- **Severity:** Blocker, Critical, High, Medium, Low, Nit, from most to least
  serious. A six-step scale from Blocker (stops the software working) to Nit
  (style only).
- **Gate:** an automatic check that passes or fails, rather than advice an
  agent may skip.
- **Token:** the unit an AI model reads and bills by, roughly a word fragment.
- **Recall (bugs caught):** the share of the known hidden bugs a review found.
- **Adversarial pass:** a step where the reviewer tries to break the change.
- **Overlay:** an optional skill added on top of the default review.
- **Fleet:** several agents working on one project at the same time.
- **Sandbox:** a fence around what an agent's commands can touch.

## FAQ

**What does it cost?** Perun is free (MIT). You pay your agent's model usage.
Start with `DIFF` or `FILE` scope to keep a first run small.

**How is this different from a good prompt?** A prompt gives one pass shaped by
the model's mood. Perun fixes the method (pinned commit, same areas every time,
an evidence line per finding, an adversarial pass, a definition of done), and its
detail files and test-covered scripts hold what one prompt cannot. The tests above
compare single passes; no test compares all these steps together with a plain prompt yet.

**Which agents work?** Any that can read files: Claude Code, Cursor, Codex,
Copilot, Gemini, Aider, Windsurf, OpenCode, Hermes, Kiro, or a plain chat given
the pasted `SKILL.md`.

**Does my code leave my machine?** Perun has no server and sends your code to no service of its own. Your agent sends code
wherever it already does. The review may fetch public standards pages to confirm
versions.

**When should I skip it?** For a throwaway script where a quick read is enough.

**Why "Perun", and why `deep-code-review`?** The repository and the default
skill are named for what it does. Perun is the project name, after the Slavic
thunder god of order.
