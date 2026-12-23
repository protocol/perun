### Added

- `perun.js.missing-await-check`: an async function of the same file used as a condition without `await`, which makes
  the check always pass.
- `perun.js.idor-no-identity-framework` (INFO lead): a NestJS `@Param`, `@Query` or `@Body` value, a Next.js App Router
  route parameter or a server action argument that reaches a by-id lookup, update or delete with no owner check in the
  same function.
- More spellings of known sinks: `require("child_process").exec`, a shell started with `-c`, file writes and deletes
  (`fs`, `fs/promises`), a `pathlib` join, `os.remove`, `requests` and `httpx` client objects, and `undici` `request`.
- Hono request accessors and tRPC procedure inputs are read as untrusted input.
- `perun.js.orm-where-from-request` (INFO lead): the whole query or body object used as a where-filter.
- More forms of switched-off TLS checks: `rejectUnauthorized = false`, a `checkServerIdentity` that returns nothing,
  `InsecureSkipVerify` in Go, and `curl -k` or `wget --no-check-certificate` in shell scripts and Dockerfiles.
- INFO leads for a token verified against a remote or shared issuer with no audience (`jwt-no-audience`) and for an
  archive entry name turned into a file path with no recognised containment check (`archive-entry-path`): in Python
  `commonpath`, `is_relative_to`, `filter=` or `members=`; in Go `filepath.IsLocal` or `strings.HasPrefix`; in
  JavaScript `startsWith`, `relative`, `includes("..")`, `isPathInside` or `isSubPath`.

### Fixed

- `perun.py.idor-no-identity` and `perun.js.idor-no-identity` no longer time out on large files. The list of identity
  names is spelled out, one pattern per name, instead of one regular expression tried on every expression. The rows
  they report are unchanged on the fixtures.
