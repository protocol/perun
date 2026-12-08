### Fixed
- `land-release.sh` refuses to stamp or tag unless the committer email ends in `@users.noreply.github.com` (override: `LAND_RELEASE_ANY_IDENTITY=1`), so a personal email can no longer reach a public tag or release commit.
