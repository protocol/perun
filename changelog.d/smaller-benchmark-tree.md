### Changed
- 524 raw benchmark outputs that no test or gate reads are no longer in the tree: the dev-set answers of the idea-critic calibration bench, the per-call outputs of the seeded security bench and one token-voice run log. The release tag v1.698.0 keeps them; each folder's README links there.
- `bench-size` now also has a ceiling for all of `docs/`, so a large new raw-output folder outside `docs/bench` fails the gate.
