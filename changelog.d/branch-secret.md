### Changed

- A diff review also runs gitleaks over the commits of the branch, not only the changed files. That pass reads the same
  accepted-finding list as the file scan. With `REVIEW_OFFLINE=1` the secret triage no longer looks up the repository's
  visibility, and says so.
