### Changed

- Scanner configuration handling: the review always runs its own semgrep rules. A repository's `.semgrep.yml` or
  `.semgrep` rules now run as a second, additional call (rule ids start with `repo.`), and one `not-checked` row says so
  if that call does not finish.
- semgrep, bandit, ruff security (`ruff-security`) and zizmor rows that a comment in the code asks to hide are now shown, and a closing line counts
  them. A comment with a reason marks its row `suppressed-with-reason: low`; in a diff review only when the diff did not
  add that line or comment. The ruff security rules and zizmor run without the repository's own configuration; the ruff
  lint pass works as before.
