### Fixed

- `supply_chain_check.sh`: when `osv-scanner` crashes, the OSV API fallback no longer drops pins silently. It now reads pins with extras or spaces around `==`, the lockfileVersion 1 `dependencies` tree npm aliases by their real name and the `*.txt` files of a `requirements/` folder.
- A requirement line or lockfile the fallback cannot read is printed as `partial coverage: FILE[:LINE] not checked` (now also `uv.lock`, `bun.lock`, `pylock.toml`, `deno.lock` and others; lockfiles first, at most 20 rows and then a count of the rest), and a partial result no longer prints `osv-scanner: no advisories`.

### Changed

- Exit codes of a partial fallback result: 1, or 0 with `--allow-skip`; a finding exits 1. Unchanged: 2 for usage errors, 3 for a skipped check, and a failure when the fallback can read nothing at all.
