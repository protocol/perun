### Fixed

- `share_learning.py` in `ask` mode with no terminal (agent sessions) now prints a prefilled GitHub new-issue link for the human to open, or the plain link plus the draft when the link would be too long, instead of a dead-end refusal that pushed operators to `auto`. Nothing is filed and `gh` is never called (#2561).
