### Changed

- The README links the leader page at the top, and its pilot link opens the pilot. The pilot is now one full review of one repository, then `/code-review` and Perun on the same pull requests, decided by a rule set before the start.
- The README and the leader page give one miss rate across the published tests with Claude models; the leader page adds the rate for three open models. The leader page gives the measured time per run and says what was not timed.
- The pull request workflow is in "Commands by task", with what it is (a plain Claude review, without the skill's checks) and what a first run needs. Getting started also says how to remove the plugin.
- Contributing names the step that rebuilds derived files before the gates, how to restore them, and what a Semgrep test must do without semgrep.

### Fixed

- The many-repository audit summary counts findings only, not "not checked" rows.
