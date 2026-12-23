### Fixed

- The opt-in PR review workflow now shows its findings: in one comment on the pull request and as at most 10 annotations on changed lines. Before, they sat in a draft review that only the bot could see. A finding with a wrong quote or a banned word is left out or shown without its text, and the others still appear. A failed run says why; when the base branch does not yet hold this version of the skill, only the job log does.
- The review job reads only the checkout and screens its output before storing it. It now needs `CLAUDE_CODE_VERSION` 2.1.257 or later.
- `finding_ground_check.py` no longer fails on a cited file that is not UTF-8.

If you copied `perun-review.yml` earlier, update the skill and then copy the file again.
