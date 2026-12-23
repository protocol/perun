### Added
- `perun_doctor.py` lists the branches on `origin` that have no open pull request (count, the 20 oldest with age and
  the command that deletes each one). It deletes nothing and says NOT CHECKED without network or `gh`, or when `origin` is a fork.
  `--branches` prints only that list; `--remote <name>` reads another remote.
- `land-release.sh publish` prints the count as one warning line for the remote it publishes to; it never blocks a release.

### Changed
- The AI eval guidance says how to fix a benchmark plan in public: an annotated `prereg/<name>` tag or a commit in an
  open pull request, never a branch without one.

size-budget-raise: .claude/skills/deep-code-review/references/testing-ai-evals.md 10259→10476 one rule on fixing a benchmark plan in advance
