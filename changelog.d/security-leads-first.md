### Changed

- A whole-project scan no longer repeats harmless rows: the asserts of a file with more than three are one row that lists every replaced line, and hidden characters are one row per line. A recurring sweep reports a grouped line or a ruff `S101-summary` row once more as new.
- Rows of a fixed list of access, secret and injection rules are now printed first, and a fixed list of style rules near the end, so more of them survive when a tool cuts long output. The hidden-character scan now stops at 400 rows per run instead of 200.
