### Added

- CWE-639 (OWASP API1:2023, broken object-level authorization) and CWE-770 (OWASP API4:2023, unrestricted resource consumption) are now wired in the standards gate, with a JavaScript and a Python semgrep taint rule each (`perun.js.idor-no-identity`, `perun.py.idor-no-identity`, `perun.js.unbounded-size`, `perun.py.unbounded-size` in `templates/semgrep-taint/authz-limits.yml`). The first reports a request id reaching a by-id lookup, update or delete in a handler that never reads the caller's identity; the second reports a request number reaching an allocation, loop bound or page size with no clamp. Guarded forms (owner filter, identity read, role middleware, `min` / `Math.min` clamp, bound check) stay silent. New class seeds and annotated fixtures cover vulnerable, guarded and mutant shapes.

size-budget-raise: .claude/skills/deep-code-review/references/standards-coverage.md 13928→14160 four partial rows became wired rows with their probes
