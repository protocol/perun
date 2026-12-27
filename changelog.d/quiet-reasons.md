### Changed
- A route that accepts a state-changing method and counts as protected only because of a Next.js middleware is now part of one medium lead for each middleware file in a full scan, because the route map does not evaluate which requests the middleware refuses. A diff review is unchanged.
- A new index without `CONCURRENTLY` on a table from an earlier migration is now also reported when the migration has other statements, once for each file.
