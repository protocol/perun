# Getting started with Perun

**You can try the review with no install by pasting one file into an AI chat.
To make every agent in a project use it, run `install.sh` from a pinned
release.**

This page covers both, plus updating and removal. Perun is a suite:
deep code review, token and cost tools, gated agentic delivery, an idea critic and
product, growth, positioning, business-ops and output-safety specialists. What it
is and which skills exist: [the README](../README.md) and the [commands by task](#commands-by-task) below.

## 1. Try it without installing

This works in any AI chat, with or without a coding agent.

1. Open [`SKILL.md`](../.claude/skills/deep-code-review/SKILL.md) and copy all
   of it.
2. Start a new chat. Paste the skill, then paste the file you want reviewed.
3. Ask: `Review this with scope FILE.`

A chat model sees only what you paste. It gets the method, severity scale, and
domain map, but not the detailed reference files, and it can't run your tests.
Treat this as a preview. For a full review, install Perun into a project where
an agent can read the files and run the build.

## 2. Install into a project

You need `git`, a terminal, and a coding agent that can open your project
(Claude Code, Cursor, Codex, Copilot, Gemini, Aider, Windsurf, OpenCode, Hermes,
Kiro, or similar).

```bash
git clone --depth 1 https://github.com/protocol/perun.git
cd perun && shasum -a 256 -c SHA256SUMS   # Linux: sha256sum -c SHA256SUMS
./install.sh --recommend /path/to/your/project       # optional: see a suggested pack, writes nothing
./install.sh /path/to/your/project                   # review only (the default)
```

Release tags lag the main branch, so this clones main; run `git rev-parse HEAD` and record the commit you reviewed. The checksum file ships in the same repository, so it catches a damaged copy, not a malicious one. `SHA256SUMS`
is rebuilt at each release: on a release commit every line ends in `OK`, and a
`FAILED` there means stop. On main, a file changed since the last release prints
`FAILED`.

The default install copies `deep-code-review` into `.claude/skills/`,
`.cursor/skills/`, and `.agents/skills/` of your project and creates or updates
a marked block in `AGENTS.md` that records the installed version and commit. It
makes no network calls and needs no `sudo`.

The installer prints, for example (shortened): `installed: deep-code-review <version> (@ <commit>) -> your-project/.claude/skills/deep-code-review`, then a `safety:` line, then `Perun installed 1 skill(s) into 3 tool folder(s) of your-project.` The "safety" line is the sandbox setting to switch on for that agent. The "3 tool folders" are where different agents look for skills, so one install works for several of them.

### Choose where it lands

| Flag | Effect |
|---|---|
| *(none)* | `.claude/`, `.cursor/`, `.agents/` skill roots + `AGENTS.md` |
| `--with-codex` | also `.codex/skills/` |
| `--with-extra-hosts` | also the Gemini, OpenCode, Copilot, Windsurf, Hermes, Kiro, Cline, Roo Code, Factory Droid, Qwen Code, and Grok Build roots |
| `--minimal` | only `.claude/skills/` + `AGENTS.md` |
| `--claude-only` | only `.claude/skills/`, no `AGENTS.md` |

Add overlay skills with the flags in the README's
[What you get](../README.md#what-you-get) table; `--full` adds delivery, critic, and
comms in one go. `./install.sh --help` is the authoritative list.

### Commands by task

Run the script commands from your project's root. A command that names a file under `.claude/skills/` needs the script install
above, because a plugin install keeps these files in its own folder. Rows marked "plugin" need the plugin install, rows marked "delivery" need
`--with-delivery`; the README's [What you get](../README.md#what-you-get) table has every skill with its flag.

| I want to | Run | I get |
|---|---|---|
| Review a diff or pull request | `/code-review` in Claude Code; elsewhere `run a deep code review DIFF origin/main` | Findings with severity, file and line |
| Audit a whole repository | `run a deep code review FULL` | A ranked report that also names what was not checked |
| Audit the security of a whole repository | `run a deep code review: security audit of this whole project (FULL scope)` | Findings, every route, and a table of what was checked and what was not. In a blind test on six small practice projects Perun found [150 of 156 planted flaws](bench/g6-data-api/ledger.jsonl); no plain prompt ran beside it. With only Perun's entry text loaded, another test found [no more flaws](perun-vs-rivals.md#h16-whole-repository-security-audit-blind-2026-12-23-exploratory-not-preregistered-not-a-win) than a plain review |
| Review every pull request on GitHub | [set up the workflow](for-fleets.md#what---with-gates-writes) | One plain Claude review comment per pull request (the skill's checks are not loaded); it never blocks a merge |
| Run the scanners without an agent | `bash .claude/skills/deep-code-review/scripts/review_checks.sh --repo . --full` | Findings of every installed scanner; missing scanners are named. At a terminal you see the counts, what did not run, the worst ten findings and where the JSON lies; a pipe or a file gets all rows as JSON, and so does a terminal under `REVIEW_JSON=1`. One `review-scope` row names code that was left out (folders such as `build/`, the scripts in `.vue`, `.svelte` and `.astro` files, submodules), where findings may be missing. Perun's own unchanged skill files are left out and counted in one `own-files` row. Without that row (a copy that came with a clone or a worktree has no install record), rows under `.claude/skills/` can be about Perun's own files too. Looks up dependency names online unless `REVIEW_OFFLINE=1` is set |
| Scan for secrets | `bash .claude/skills/deep-code-review/scripts/review_checks.sh --repo . --full --only gitleaks` | One row per likely secret in the files and the git history, with file and line and without the value; needs gitleaks installed. An empty list means gitleaks matched nothing, not that no secret exists |
| See which scanners ran | `bash .claude/skills/deep-code-review/scripts/review_checks.sh --repo . --full > findings.json` | The closing lines on screen say which analyzers ran, which did not and why, and which are missing; findings are in `findings.json`. The command exits 0 with findings too |
| Check dependencies for known holes | `bash .claude/skills/deep-code-review/scripts/supply_chain_check.sh --online .` | One result per check; a missing tool counts as incomplete. `--online` sends package names and versions to api.osv.dev |
| See which routes have no sign-in check | `python3 -I .claude/skills/deep-code-review/scripts/route_auth_map.py .` | One line per route with the check it found; routes that rest on one middleware, wrapper or guard share a line (`--each` lists them one by one). A guard of your own that the check does not know: read it, then import it as `requireAuth` (`import { apiGuard as requireAuth }`); the row goes, and this command shows it again when the call is removed (a recurring sweep that named it before can stay silent). The check sees the call, not its answer: a handler that drops the answer, or asks after the write, gets no row. A `route-auth-ok` comment on the route's line or the line above hides the row for good, even after the guard is gone |
| Check a GitHub repository's settings | `python3 .claude/skills/agentic-delivery/scripts/repo_settings_audit.py OWNER/NAME` (delivery) | One row per weak setting; some need an administrator's token |
| Attack a plan before you decide | `/perun:critic "<plan>"` (plugin) | HOLD, REVISE or pass, with reasons |
| Build a change with the checks included | `/perun:deliver "<change>"` (plugin) | A tested, reviewed change; push and merge wait for your approval |
| See what a session cost | `/perun:cost-retro` (plugin) | The spend and what would have been cheaper |
| Check an install | `python3 scripts/perun_doctor.py /path/to/your/project`, from the Perun clone | What is wired, stale or missing |

Which scanner covers which class of flaw: [standards coverage](../.claude/skills/deep-code-review/references/standards-coverage.md).
What each scanner needs: [tool hub](../.claude/skills/deep-code-review/references/tool-hub.md).
Languages, license, network need and install per tool: [tool coverage](tool-coverage.md).

If you already run another delivery framework, keep it and install review only.

## 3. Run your first review

Open the project in your agent and ask in plain words, or use the slash command
where your agent supports one:

```
/deep-code-review FILE src/auth.ts         # named files
/deep-code-review FULL                     # the whole repository
run a deep code review DIFF origin/main    # agents without /code-review: this branch's changes
```

In Claude Code, review a diff or pull request with `/code-review`
([why](../README.md)). Use `FULL` for the whole repository; it reads and costs
more than `FILE`. The typed `/perun:` commands exist only with the plugin
([README](../README.md)). The
agent first prints a short block stating the scope, the exact commit it pinned,
and the project type, then works through the phases. You get a short summary
in chat; the full findings table goes outside the repo unless you ask for it in
a `code-review/` folder. To compare a later run with this one, save the report and
add to the next request: `say for each finding in <saved report> whether it is
fixed, still open or not checked again`. A worked example:
[`example-review-report.md`](example-review-report.md).

**When it matters, audit twice.** One audit does not name every fault. At the end
of the first audit, ask it to save the full report outside the repository, for
example as `~/audits/report-1.md`. Keep it out of `code-review/`: an audit loads
the report it finds there, so the second one would not be independent. Run the
second audit in a new session, ask it to save `~/audits/report-2.md`, then ask:
`join the findings of ~/audits/report-1.md and ~/audits/report-2.md: one row per
fault, the higher rating, and check each row again in the code`.

We recorded 24 audits of six public projects, four for each project. Of every 100
faults that the four named together, one audit named 89, two named 95 and three
named 98, at any rating, even as a lead. Named as Medium or higher: 73, 88 and
95. Faults that all four missed are not in this count. Wrong findings add up as well, which is why
each row is checked again, and the second audit costs as much as the first.

**Audit many repositories:** start with the [org repo inventory](../.claude/skills/deep-code-review/references/tool-hub.md#org-repo-inventory-own-script-not-run-by-review_checkssh);
the batch audit is described in the same section. For private repositories it reads
`ORG_AUDIT_TOKEN`. The [settings audit](../.claude/skills/deep-code-review/references/tool-hub.md#repo-settings-own-script-not-run-by-review_checkssh) needs
`install.sh --with-delivery`.

Each batch run also writes `PAGE-DATE.md` in its `--out` folder, one page over all repositories; `--page` renders the newest again without a scan. To compare next month, use the same folder and the same Perun copy, not updated in between:
rows of two pages can be compared only when both print the same Perun version and checks value. A scanner that was updated in between can still add or remove rows.

Scanners are optional: in your project folder, `bash .claude/skills/deep-code-review/scripts/provision_tools.sh --print` prints one line that installs the missing ones, and you run it yourself. On Linux x86_64 without Homebrew it installs gitleaks, trufflehog, semgrep, trivy, osv-scanner, bandit and ruff; the list above the line names the rest.

In a plugin install each review is recorded on your computer for the weekly card (`/perun:perun`). `PERUN_VALUE_LINE=off` (for example under `env` in `.claude/settings.json`) switches the record off; `PERUN_VALUE_LINE=on` also prints one line after each review.

### Write down your priorities (optional)

Put a `PRIORITIES.md` in the project folder: best first, `Not now` last, `#N` is
optional, and you delete finished entries.

```text
1. #12 Fix checkout timeouts
2. #15 Invoice export to CSV
3. #20 Search by customer name

Not now: dark mode, mobile app, rewrite in Rust
```

When a request goes against the list, the agent is told to say so in one line
and then do the request as asked:

| You type | The reply starts with (only `Priorities:` is fixed) |
|---|---|
| `Add a dark mode toggle to the settings page` | `Priorities: PRIORITIES.md lists dark mode under "Not now". Better: first #12 Fix checkout timeouts.` |
| `Fix the checkout timeouts` or `Fix the typo in the README` | no such line |

- **Works in** Claude Code, with the plugin or with `install.sh --with-delivery`
  or `--full` (its hooks need `jq`). Plain `install.sh` adds no hooks. Other tools
  are not tested.
- **Limits:** the line comes from the model, so it can be missing or wrong, and no
  line does not mean that the request fits. The agent reads the first 2,000 bytes.
  A change to the file counts from the next new session, `/clear` or compaction. If
  the plugin loads late, the first request can miss it.
- **Off switch:** rename the file.

## 4. Update or remove

<a id="update-now"></a>
**Update now.** To take the newest release without waiting (the one place these
steps live; the README links here):

1. Clone the repository, or pull your existing clone:
   `git clone https://github.com/protocol/perun.git` (or `git -C <clone> pull --ff-only`).
2. On each installed target run `DCR_NO_PULL=1 bash <clone>/scripts/update-installed.sh <target>`:
   the home directory first (`~`, for a user-global install), then the project root.
   It replays the install flags recorded for that target. Open sessions pick up the
   new skills and hooks without a restart; only a model change waits for the next session.
3. Plugin install: `claude plugin update perun@perun`; a new session loads the updated plugin. Nothing updates the plugin by itself until you turn auto-update on for the `perun` marketplace in `/plugin`.

<details>
<summary>How automatic updates work: cooldown, when they cannot reach an install, one copy per install</summary>

**Update (script installs):** with the operating layer (the default for `--with-delivery` and
`--full`), updates are automatic. A SessionStart/UserPromptSubmit hook checks the
newest `vX.Y.Z` tag on the remote you installed from, at most once every 6 hours (a user-global install is checked too, see below),
in the background, and re-applies your recorded install flags from it with
`scripts/update-installed.sh`. Your existing settings win and backups are written.
It skips while a merge or train lock exists or you edited one of Perun's skill files,
and appends one line per run to `~/.cache/perun/auto-update.log`. Open sessions
pick up the new skills and hooks without a restart; only a model change waits for
the next session. Turn it off with `"auto_update": "off"` in `.perun/policy.json`
or `install.sh --no-auto-update`. This runs the release's own install code, so
install only from a remote you trust. Before running it, the updater refuses a
local tag that moved, requires the tag's commit to be on the remote's `main`, and
checks the skill files against `SHA256SUMS` (the installer scripts are not in it). `SHA256SUMS`
comes from the same tag, so it proves skill-file integrity, not authenticity: trust rests
on the repository owner's tags and `main`.

**Cooldown.** The updater applies a release tag only after it has been first seen
for `auto_update_delay_h` hours: default 72, so a bad tag can be caught and
withdrawn before it reaches you. Set it in the policy file (`$PERUN_POLICY` when set, else the nearest `.perun/policy.json`
at or above the target; a global install reads `~/.perun/policy.json`); `0` applies a new tag at once. A tag younger than that is logged as "waiting cooldown", not applied.

**When auto-update cannot reach an install.** Two cases need you, and
`python3 scripts/perun_doctor.py` reports both. (1) A user-global install at
`~/.claude/skills` auto-updates after the cooldown unless auto_update is off in the opened project's policy or in `~/.perun/policy.json`
(default on), and only when `~/.claude` has the install marker `.perun-install.json`; without it, it stays manual. It is checked only when a session starts in the home folder or in a project with its own Perun install that has not turned updates off, so if you work only in projects without one, update it by hand. The doctor's
"global copy" and "newest release" rows print the command to run, and the latter shows
the updater's last log line (its skip reason). Global and non-git targets skip the git and
repo checks. (2) If the permission classifier denies the updater ("Code from External"),
or the agent's own sandbox write-protects the `.claude` skills, hooks or settings,
Perun does not bypass it: run the same command yourself, with the `!` prefix inside Claude Code.

**One copy per install.** `install.sh` writes the real skill copy to `.claude/skills`
and symlinks `.cursor/skills` and `.agents/skills` (and other hosts) to it, so
copies cannot drift. If a symlink cannot be made, or you set `DCR_COPY_HOSTS=1`, it
writes real copies and the doctor's "drifted copies" row flags any that differ from the
`.claude` copy by hash.

</details>

Without the operating layer, pull or check out a newer release tag in your clone,
verify the checksums, and run `install.sh` again with the same flags. It copies
files; it never symlinks, so nothing changes until you re-run it.

To compare an installed copy's version with upstream `main`, run
`scripts/skill-drift-check.sh` from the clone. It reads
`~/.claude/skills/deep-code-review/VERSION` by default; for a project install,
set `DCR_INSTALLED_VERSION_FILE=/path/to/your/project/.claude/skills/deep-code-review/VERSION`.
It needs an authenticated `gh` CLI, exits `1` only when both versions were read
and differ, and exits `0` when they match or it can't check. `main` can be ahead
of the latest release tag, so a mismatch right after a pinned install is
expected.

**Remove:** for the plugin, `claude plugin uninstall perun@perun`. For a script install, run `python3 scripts/perun_uninstall.py <repo>` (dry run), then add `--apply`; it undoes
everything the install recorded. By hand instead: delete the skill folders it created under `.claude/skills/`,
`.cursor/skills/`, `.agents/skills/` (and any extra host roots), and delete the
`<!-- deep-code-review:begin -->` … `<!-- deep-code-review:end -->` block from
`AGENTS.md` (plus the `dcr-overlays` block if you installed overlays). If the
installer replaced an older copy, that copy is under `.<host>/skill-backups/` (a copy identical to the new one, or to the unedited copy the previous install wrote, is not kept; install never deletes any other backup).

## Next

- Running several agents in parallel: [`for-fleets.md`](for-fleets.md).
- Token cost tips: [`token-cost-tips.md`](token-cost-tips.md). Roadmap: [`roadmap.md`](roadmap.md).
- Install safety and verification: [`SECURITY.md`](../SECURITY.md).
