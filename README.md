# Perun

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Perun is a set of written instructions that make an AI coding assistant review,
audit and deliver software the same careful way every time, and show its evidence.**

For a diff or pull request, use Claude Code's `/code-review`: it found more of the known bugs. Use Perun to audit a whole
repository, or for its security, data, CI and privacy checklists. It has no measured lead there yet
([does it work?](#does-it-work)). Commands for each task: [getting started](docs/getting-started.md#commands-by-task).
What comes next: [roadmap](docs/roadmap.md).
Deciding for a team? Read [Perun for leaders](docs/for-leaders.md).

**Install as a Claude Code plugin (fastest, no download):**

```
/plugin marketplace add protocol/perun
/plugin install perun@perun
```

Claude Code does not update third-party plugins by itself. Turn it on: `/plugin`, **Marketplaces**, `perun`, auto-update.
Or update by hand: `claude plugin update perun@perun`.

The plugin installs every skill, while `install.sh` ([other ways](#other-hosts-and-installsh)) defaults to review-only.
Then ask your agent: `run a deep code review FULL` (the whole repository; it reads and costs more than a diff
review). With the plugin you can also type `/perun:review`, `/perun:deliver`, `/perun:idea`, `/perun:critic`,
`/perun:council`, `/perun:cost-retro`, `/perun:perun` or `/perun:perun-run`.

## What you get

| Skill | Use it when you want to | Installed by `install.sh` |
|---|---|---|
| `deep-code-review` | review, audit or harden a repo, PR or diff | default |
| `agentic-delivery` | build a feature under gated delivery | opt-in: `--with-delivery` |
| `idea-critic` | attack a plan before a decision | opt-in: `--with-critic` |
| `communication-structure` | write a short PR body, status update or report | opt-in: `--with-comms` |
| `agentic-ceo` | route a multi-skill session | opt-in: `--with-ceo` |
| `product-discovery` | decide whether something is worth building | opt-in: `--with-discovery` |
| `growth-analytics` | choose a main metric and read a funnel | opt-in: `--with-growth` |
| `positioning` | shape a value proposition | opt-in: `--with-positioning` |
| `business-ops` | do pricing arithmetic; route legal or tax to a professional | opt-in: `--with-business` |
| `product-output-safety` | govern harm from your product's AI outputs | opt-in: `--with-output-safety` |
| `contribution` | send a privacy-safe upstream pull request | opt-in: `--with-contribution` |

Also covered: token and cost optimisation (token reports, auto-compact plus handoff, model-tier guidance).

## See it work

```mermaid
flowchart TD
    A[Read every hunk] --> B[Ask what input or caller breaks]
    B --> C[Test each branch with odd inputs]
    C --> D[Trace a plausible input through cited lines]
    D --> E[Keep findings at confidence 80 or more]
    E --> F[Name the test pinning each guarantee]
    F --> G[Report worst first with file and line]
```

One run on a [small fictional sample](docs/example-diff-review.md). Its project rule:

> Every query on `invoices` is limited to the caller's organisation (`org_id = req.user.orgId`).

The offending line in the change:

```diff
+    'SELECT number, amount_cents, currency, status, paid_at FROM invoices WHERE id = $1',
```

Perun's comment, shortened at `[…]`:

> **Critical: the receipt query isn't limited to the caller's organisation**
> `src/routes/invoices.js:30` (confidence 100)
>
> The query filters only on `WHERE id = $1`, which breaks project rule 1. […]
>
> **Failing case:** a user in organisation A requests `GET /invoices/57/receipt`, where invoice 57 is a paid invoice of organisation B. They get 200 with B's invoice number, total, currency and payment date. […]

[Full page](docs/example-diff-review.md): diff, whole answer and fix. Longer: a [fictional report](docs/example-review-report.md).

## Does it work?

`claude-sonnet-5-5` unless noted. Perun missed about 20 to 70% of known bugs, depending on the test; keep people reviewing.

- **Against a plain prompt, no clear recall gain.** 22 cases: 0.591 each; precision 0.824 against 0.619. [Tables](.claude/skills/deep-code-review/scripts/fixtures/bench-results.md)
- **Against `/code-review`, it loses strict recall (2026-12-07).** 22 cases: 0.591 against 0.818 (-0.227, interval -0.409 to -0.045); precision, F1 tie.
- **Whole-repository audit: [not a win](docs/scoreboard.md).** 46 cases, `claude-sonnet-5-6`, exploratory, no other scanners, git or network: Perun 1.697.0 found 37, plain review 38.
- **Ties.** All in F1. On `claude-opus-5-5`, 0.777 against 0.772 plain (interval -0.051 to +0.061). With tools, 50 cases: 0.601 against 0.563 (interval -0.006 to +0.086). Three other review skills, 37 cases: 0.442 against 0.430, 0.451 and 0.422. [Rivals](docs/perun-vs-rivals.md#review-results-first-published-in-the-readme), [matrix](docs/capability-matrix.md)
- **A caught bug costs more.** 22 patch-only cases: $0.093 per caught bug (review calls only) against $0.030 for Anthropic's toolkit reviewer, 3.1 times. False alarms per case: equal (0.50). [Cost](docs/review-cost-per-recall.md).
- **Large changes need spend.** 78 ranges: one pass found 31% with or without Perun; five passes 47%, chunked 46%, both 58%. [Details](docs/perun-vs-rivals.md#review-results-first-published-in-the-readme).
- **Unmeasured:** time and money saved, and the effect of the sandbox advice.

## Other hosts and install.sh

<details>
<summary>Codex, Gemini CLI, GitHub Copilot CLI, and the install script</summary>

You need `git`, a terminal and an AI coding agent such as Claude Code or Cursor (the installer lists the others it supports). No terminal? Paste the skill into any AI chat: [getting started](docs/getting-started.md).

- **Codex:** `codex plugin marketplace add protocol/perun`, then `codex plugin add perun@perun` (smoke-tested against a local checkout).
- **Gemini CLI:** `gemini extensions install https://github.com/protocol/perun` (loads `AGENTS.md` as context only; not smoke-tested, the CLI is not installed here).
- **GitHub Copilot CLI:** `copilot plugin marketplace add protocol/perun`; Copilot also reads the shipped `.claude-plugin/marketplace.json` (not smoke-tested).

Script install. It copies text files only, with no admin rights, and adds files inside your project's `.claude`, `.cursor` and `.agents` folders and a marked block in `AGENTS.md` ([`install.sh`](install.sh)).

1. **Download Perun:** `git clone --depth 1 https://github.com/protocol/perun.git`
2. **Install it into your project:** `perun/install.sh /path/to/your/project`
3. **Ask your agent to review a real file you care about.**
   Type `run a deep code review FILE src/checkout.py` (`FILE` is a literal keyword; put your own file's path after it).
4. **Check the install** with the command the installer printed last: `python3 perun/scripts/perun_doctor.py /path/to/your/project`

Step 2 prints (shortened):

```
installed: deep-code-review <version> (@ <commit>) -> your-project/.claude/skills/deep-code-review
safety: Claude Code: OS sandbox is off by default; set sandbox.enabled=true (or run /sandbox) and keep allowUnsandboxedCommands=false. https://code.claude.com/docs/en/sandboxing
Perun installed 1 skill(s) into 3 tool folder(s) of your-project.
Next, run this one command to confirm it works: python3 perun/scripts/perun_doctor.py your-project
```
</details>

## Update Perun

The **plugin** and **script** (`install.sh`) installs update differently. Steps, the 72-hour
auto-update cooldown and the `!` prefix for sandbox-blocked commands: [Update now](docs/getting-started.md#update-now).

## Safety

Perun is instructions, not a service: your code goes only where your agent
already sends it. Switch on your agent's sandbox and keep human review
([host safety](docs/host-safety.md), [`SECURITY.md`](SECURITY.md)).
Before you trust a skill you did not write, run
`python3 perun/scripts/audit_skills.py path/to/skills` (exit 2 = findings; `--help` lists what it checks and its limits).

## Who it's for

- **Engineers:** a repeatable review of a file, a branch or a whole project, with evidence for every problem.
- **Team leads:** a ranked report you can check, and a [team-wide plugin install](docs/team-install.md). Time and money saved are unmeasured, so none is claimed; estimate them with the formula and [three-step pilot](docs/for-leaders.md#three-step-pilot) in [Perun for leaders](docs/for-leaders.md). Write a `PRIORITIES.md`, and the agent is told to say in one line when a request goes against it ([how](docs/getting-started.md#write-down-your-priorities-optional)).
- **Non-technical teams:** no licence fee ([MIT](LICENSE)), only your AI usage cost, and a plain-English summary of risks and decisions.

## About the name

Perun is the project's name (after the Slavic thunder god of order). The
code-review skill inside it is still called `deep-code-review`, after what it does.

## Learn more

- [Perun for leaders](docs/for-leaders.md): what it gives your team, a pilot plan, limits and an FAQ.
- [Getting started](docs/getting-started.md): every install option, optional skills, updating and removing.
- [Scoreboard](docs/scoreboard.md): one generated row per skill or feature and rival: win/tie/loss, cost and token ratios, UNMEASURED where no result exists.
- [Perun vs other skill bundles](docs/perun-vs-rivals.md): the evidence log behind the scoreboard, with measured ties, losses and token overhead.
- [Technical overview](docs/technical-overview.md): mechanisms and engineering detail.

Contributing: [`CONTRIBUTING.md`](CONTRIBUTING.md), rules in [`CLAUDE.md`](CLAUDE.md), verified standards in [`docs/standards-index.md`](docs/standards-index.md), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md), [CI status](https://github.com/protocol/perun/actions/workflows/ci.yml). The [test method](scripts/bench_corpus.py) and [cases](scripts/eval-fixtures/bench/) behind the numbers are in the repo.
