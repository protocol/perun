# Contributing

Thanks for improving Perun. The engineering standards, the
definition of done, and the hard rules for this repository live in
**[`CLAUDE.md`](CLAUDE.md)** — it is the single source of truth and governs every
change. Read it first; the essentials are only summarized here.

## The essentials

- **One home per skill.** Each skill lives only in `.claude/skills/<name>/`. Never
  create a second copy: `install.sh` copies from there.
- **No duplication.** `SKILL.md` holds the map and the concise checklists; each
  `references/*.md` holds the depth `SKILL.md` doesn't. Link, don't restate — and
  every reference must be routed from `SKILL.md`.
- **Verify before you cite.** Any standard, version, or date added to the skill or
  to `docs/standards-index.md` must come from a source you fetched, recorded with
  its URL and verification date. Never paste a remembered link.
- **Prose lessons carry a mechanism.** A commit that edits a skill's `SKILL.md` or
  `references/*.md` must also touch an eval, a skill script, or
  `scripts/test-ci-gates.sh`, or carry a `No-Mechanism-Reason:` trailer; a
  version-stamp-only `SKILL.md` bump is exempt. See the definition of done in
  `CLAUDE.md`.
- **No fabrication, no private data.** See `CLAUDE.md` for the hard confidentiality
  and no-fabrication rules; they apply to code, comments, docs, commits, and git
  history.
- **Semgrep rules** live in `.claude/skills/deep-code-review/templates/semgrep-taint/`. The `perpr` CI legs
  have no Semgrep, so a live check there prints `SKIP` and passes. Also add a case under
  `bench/class-seeds/cases.d/`, or put the line `# semgrep-live-test` into your test: the `real-hub` job runs
  every marked test through [`scripts/semgrep-live-tests.sh`](scripts/semgrep-live-tests.sh).
  A marked test must also, with `REQUIRE_SEMGREP=1` and no semgrep, exit nonzero and print `REQUIRE_SEMGREP`.

Optional: `python3 scripts/mutation_safety.py [heavy_gate|perun_policy|secret_scan] --python <venv python with mutmut>` reruns the mutation score for the safety scripts in a scratch tree (CI does not run it; `destructive_guard` is not scored).

## Releasing without version collisions

Parallel lanes must not bump the version: each one claims "main + 1" and all but one collide.

- **Lane:** add `changelog.d/<slug>.md` (the body for the release heading: `### Added` plus bullets;
  put any `size-budget-raise:` marker here). Do not touch `VERSION`, `metadata.version`,
  `plugin.json` or the top of `CHANGELOG.md`. Do not commit derived files `SHA256SUMS`, `INDEX.md`
  or `size-budgets.tsv` rows: they make PRs conflict. CI rebuilds them
  for an unlanded PR (`scripts/regen-unlanded.sh`; the size ratchet still compares the rebuilt rows to
  main), and the land commit carries them and is checked byte-for-byte. Register a new test by adding
  `scripts/ci-tests.d/<slug>.sh` (one command line), not a line in `ci.yml`. It runs as `bash -e scripts/ci-tests.d/<slug>.sh`, as in CI; the `scripts/test-*.sh` it calls run with plain `bash` (some expect a failing command and stop early under `-e`). CI splits the registrations over the
  parallel `perpr` legs by recorded seconds (`scripts/ci-durations.tsv`: the longest test goes first, to the least-loaded leg; a
  test with no row counts as the median, so adding one needs no table edit; `*.bg.sh` ones go round-robin;
  `SHARD=i/N bash scripts/ci-tests-shard.sh` lists leg i's of the N legs), so a test must not rely on another registration having run first.
  `bash scripts/run-ci-tests.sh --affected` runs the registered tests a changed file can reach plus those that read the whole tree (the pre-push default),
  so run it before pushing: it rebuilds the generated lists first, and tests picked by hand miss that.
  Raw benchmark runs are not in the tree: `bash scripts/fetch-bench.sh` restores them from tag `v1.697.0`
  (without them, the checks that recompute recorded results print `SKIP`, or fail under `REQUIRE_BENCH=1` as in CI).
  Inputs frozen by landed benches (`SHA256-frozen.txt`) stay in the tree, as do all of `docs/bench/comms-r5-1017` (its frozen list has an unreadable line) and the evil-twin runs (their hash-frozen driver cannot check for missing data). Never move or delete tag `v1.697.0` (the only tree-level copy of those runs) or `v1.698.0` (the folder READMEs restore removed raw output from it).
  `bash scripts/ci-gates.sh fragments --config scripts/size-budgets.tsv changelog.d` checks the fragment's marker
  lines and headings (hooks, land and CI run it), so a malformed fragment fails your
  commit, not the release.
- **Test-time table:** refresh `scripts/ci-durations.tsv` when the slowest `perpr` leg's `Per-PR tests` step is more than 20%
  over the fastest on a PR run (until then a new test counts as the median, so only the balance drifts). Save the job log of
  every `perpr` leg as `leg1.log` ... `legN.log` (`gh api --allow-escape-sequences repos/<owner>/<repo>/actions/jobs/<job id>/logs`; the job id is in
  the job's URL on the run page), rebuild the rows (the seconds between consecutive `== <registration>` lines, rounded, at least 1)
  and put them under the table's header with its run id and date updated:

  ```bash
  awk 'FNR == 1 { p = "" } $2 == "==" && $3 ~ /^scripts\/ci-tests\.d\// { t = substr($1, 12, 2) * 3600 + substr($1, 15, 2) * 60 + substr($1, 18); d = t - q; if (d < 0) d += 86400; if (p != "") print p "\t" (d < 1.5 ? 1 : int(d + 0.5)); p = ($3 ~ /\.bg\.sh$/ ? "" : $3); q = t }' leg*.log | LC_ALL=C sort
  ```
- **Land** (maintainers, at merge time): on the branch, run `bash scripts/land-release.sh`. Under a lock it merges `origin/main`
  (generated-file conflicts are regenerated, anything else aborts), stamps the next minor across the
  lockstep set, folds the fragments into `CHANGELOG.md`, regenerates, and commits. Push and merge as
  usual. A lane that lands second re-runs the same command: no hand rebump, no force-push.
- **Batch:** when several pull requests are ready, run it only on the last one. A version stamp needs no pull request of its own.
- **Branches:** push a branch only together with its pull request (registering a benchmark, below, is the one exception).
- **Registering a benchmark** before its run: push a branch with the frozen files, tag the same commit `prereg/<name>`, push the
  tag, then delete the branch. Do not give the branch the name of the tag: git refuses to push a name that is both. Put `@@` into made-up keys that look real, or GitHub refuses the push. GitHub's activity view records when a branch was pushed; its documentation lists no tag pushes.
  Many branches named in older benchmark records are now tags `archive/<name>`; not every one was kept.
- **PR body:** one `Closes #N` line per issue. `Closes #a, #b` closes only `#a`.
- **Check:** `bash scripts/test-land-release.sh` lands two fragment branches back-to-back.

## Recording a fixed miss

A real miss is a problem in real use that Perun did not report, and that has a public issue.

1. The miss has a public issue with a made-up example.
2. The pull request with the fix adds a test with made-up examples and a row in `docs/real-misses.tsv`.
3. CI runs that test on the last release and refuses the row unless it fails there with `old_output`.
4. The next release text shows it.

If a published row turns out to be false, correct that release page and its part of `CHANGELOG.md`, and put "Withdrawn:" in front of `what`; do not delete the row.

## Where work lives

| What | Where |
|---|---|
| Plan | The open issues in the four [milestones](https://github.com/protocol/perun/milestones). An open issue without a milestone is not planned. |
| State | Pull requests. No page repeats it. |
| Shipped | [Releases](https://github.com/protocol/perun/releases) and [`CHANGELOG.md`](CHANGELOG.md). |
| Decisions | [`docs/decisions.md`](docs/decisions.md). |
| Numbers | [`docs/scoreboard.md`](docs/scoreboard.md), generated. The raw benchmark runs are at the tags `v1.697.0` and `v1.698.0`. |
| Evidence | The tags `archive/*`, `g1-frozen/*` and, for new benchmarks, `prereg/*`. |
| A security problem in Perun | A private report, as [`SECURITY.md`](SECURITY.md) says. An issue only if the problem is already public. |
| Findings about other repositories | Never here. |

A new page replaces an old one or names its reader. How Perun is run on itself: [`docs/self-improvement.md`](docs/self-improvement.md).

## Before you open a PR

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) is the one blocking run of the full suite
(`scripts/test-ci-gates.sh`; `pipeline_hub.py` in `.claude/skills/agentic-delivery/scripts/` prints current run times). Run the quick tier below before you push; the
push hook only checks conflict markers, the privacy scan of changed files, that every commit email is a noreply form (`git config user.email <id>+<user>@users.noreply.github.com`), and your configured tier. Repeating the full suite locally buys no extra safety and costs more
than the CI run it could save, so run it yourself only when you change `scripts/ci-gates.sh`,
`scripts/test-ci-gates.sh` or `dcr-gates.sh`.

```bash
git config core.hooksPath .githooks   # once per clone: turns the push hook on
for d in .claude/skills/*/; do bash scripts/ci-gates.sh routing --max-bytes 24000 "$d"; done
bash scripts/ci-gates.sh version .
bash scripts/ci-gates.sh privacy --banlist .banlist.txt .
bash scripts/ci-gates.sh enumeration .
bash scripts/regen-unlanded.sh "$(git merge-base HEAD origin/main)"   # rebuilds derived files as CI does; do not commit them
bash scripts/ci-gates.sh size --config scripts/size-budgets.tsv .
python3 scripts/eval_predicates.py --selftest
bash -n install.sh
```

Before you commit, restore the rebuilt files: `git restore SHA256SUMS scripts/size-budgets.tsv '*INDEX*.md'`.

Green gates, the definition of done in `CLAUDE.md` satisfied, and a one-line note
of what you verified in the PR body. Each skill `description` must be ≤1024
characters (Agent Skills spec).
