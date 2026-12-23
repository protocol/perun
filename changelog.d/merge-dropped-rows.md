### Fixed

- `merge_findings.py` reads `review.scope` from the machine report, so a full or single-file audit keeps low-confidence findings.
- Every dropped finding is now listed in `dropped_rows` with its reason, and a row absorbed as a duplicate names the surviving row in `merged_into`. The cap and the merge rule are unchanged.
- `post_review.sh` applies the verdict rules before posting and refuses unrated, rejected and `needs_validation` rows, and rows without an id or a title (an id must be a text value, a title of only spaces does not count), with their ids instead of failing with a traceback. Rows without a `verdict` field are not checked for an evidence chain. Dropped rows are never posted.
