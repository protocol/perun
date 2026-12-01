### Fixed

- The machine-wide heavy gate no longer counts the merge pool's short pre-push checks as heavy work while load is under half the core count and fewer than 3 are held, so fix lanes stop spending their whole wait budget without running a test. The train lease and every other lease kind still close the gate (#2523).
