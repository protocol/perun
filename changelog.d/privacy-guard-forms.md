### Added
- The privacy guard now also checks the text of `gh pr review` and `gh pr merge` (subject and body), `gh` writes that put `-R`/`--repo` before the verb, quoted values attached to their option (`-m"text"`), and `git --git-dir|--work-tree DIR tag`. Refs #2743.

### Fixed
- The outcome-claim guard no longer warns on "I resolved the merge conflicts on #51"; another claim word (fixed, faster, done) in the same sentence still counts. Refs #2741.
