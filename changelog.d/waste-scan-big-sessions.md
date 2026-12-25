### Fixed

- `spend_hub.py` now measures very large sessions in its savings part. It streams each transcript and keeps only what the report reads, so `--max-mb` (default 512) caps the estimated memory of the kept data instead of the file size. Refs #1567.
