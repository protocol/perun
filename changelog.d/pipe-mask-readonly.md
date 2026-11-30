### Fixed

- `pipe_mask_guard.py` no longer warns on read-only commands (search, print, list, read-only version control) or on a gate word in an earlier command. It now splits the command on separators and newlines, checks each pipeline stage, and handles heredocs, comments, quoted strings, `$(...)` bodies and `sh -c` bodies; a `sh -c` body piped to a reader is caught. Gate runs through a renamed temp copy or a `$`-path are still caught. The pipefail/PIPESTATUS skip is unchanged.
