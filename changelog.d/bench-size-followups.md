### Changed
- CI: `ci-gates.sh bench-size --base <ref>` now fails closed when the config is absent at the base path but the base holds a file of the same name at another path (moved config), instead of printing SKIP; SKIP stays only when the base has none. The bad-count test cases are now separate (the empty-bytes case was joined to its neighbour) (refs #2531).
