### Fixed

- `org_inventory.py --results-dir` now reads the file names the organisation audit driver writes (`<owner>__<repo>-<date>.json` and `summary-<date>.tsv`), so driver results are no longer reported as not checked.
- A repository counts as covered only when the newest summary row says OK and that run's JSON file is a JSON array. An empty, broken or unrelated file no longer counts.
- Each repository that is not covered is listed as partial, failed or not run, followed by one `coverage:` total line.
