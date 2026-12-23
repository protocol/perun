# Team-wide install through a Claude Code plugin marketplace

This repository is its own marketplace (`.claude-plugin/marketplace.json`, name `perun`, one plugin,
`perun`, source `.`). Schema and behavior below follow the Claude Code plugin docs, verified
2026-10-07 (URLs in [`standards-index.md`](standards-index.md)).

```bash
claude plugin marketplace add protocol/perun   # or /plugin marketplace add ... in a session
claude plugin install perun@perun
```

Run it as `/perun:review [DIFF <base> | FULL | FILE <paths>]`, `/perun:deliver <change>`
or `/perun:cost-retro`; every skill is also `/perun:<skill>`.

**Org admins** push it to every machine with managed settings (server-managed, MDM, or a
`managed-settings.json` file):

```json
{
  "extraKnownMarketplaces": {
    "perun": { "source": { "source": "github", "repo": "protocol/perun" }, "autoUpdate": true }
  },
  "enabledPlugins": { "perun@perun": true }
}
```

**Updates.** Each release bumps `plugin.json`'s `version` (the only version field; the marketplace entry
carries none), and a user receives a new copy only when that version changes. Background auto-update is off
unless the user enables it or the managed entry sets `"autoUpdate": true` as above. Without it, run
`/plugin marketplace update perun` or `claude plugin update perun@perun`, a new session loads the updated plugin (see [Update now](getting-started.md#update-now)).

**Smaller clones.** `docs/bench/` holds the benchmark summaries and their frozen inputs; removed raw runs are at the tags `v1.697.0` and `v1.698.0`.
No installer, updater or hook reads that folder at runtime, but the repository's own CI tests
and bench scripts (`bench_check.py`, `bench_verdict.py`, `ci-tests.d/bench-payload.sh` and others) need the full
tree, so use a sparse clone only for installs, not for development. In the marketplace clone and any
auto-update clone, leave that folder out of the working tree (the clone path below is the Claude Code default):

```bash
cd ~/.claude/plugins/marketplaces/perun
git sparse-checkout set --no-cone '/*' '!/docs/bench/'
```

The setting is stored in the clone's git config, so later `git pull` updates keep skipping the folder.
For a fresh clone that never downloads the file contents:
`git clone --filter=blob:none --no-checkout https://github.com/protocol/perun.git perun && cd perun && git sparse-checkout set --no-cone '/*' '!/docs/bench/' && git checkout main`.
To undo: `git sparse-checkout disable`. A full clone still holds the history of those runs.

**Pinning.** Tracking `main` is the default. To hold a team on a release, add the marketplace with a ref:
`.../perun#<tag-or-branch>` (or `"ref"` in the managed `source`) and set `"autoUpdate": false`.
Release tags can lag the version; check `git ls-remote --tags` for what exists before pinning.

Scanners are optional: in your project folder, `bash ~/.claude/plugins/marketplaces/perun/.claude/skills/deep-code-review/scripts/provision_tools.sh --print` prints one line that installs the missing ones, and you run it yourself. On Linux x86_64 without Homebrew it installs gitleaks, trufflehog, semgrep, trivy, osv-scanner, bandit and ruff; the list above the line names the rest.

**Spend and cost.** Name API keys `<tracker-project-id>-<handle>` and total an export per project
(`agentic-delivery/scripts/spend_report.py`); see [`token-cost-tips.md`](token-cost-tips.md).

**Host safety.** Which agent hosts have an OS sandbox and what to set: [`host-safety.md`](host-safety.md).
