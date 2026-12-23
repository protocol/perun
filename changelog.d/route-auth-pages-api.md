### Fixed
- The route map no longer lists a file under `pages/api` as a route when its text shows nothing that could be a served export, such as an Angular component. An `index.ts` with `export * from`, a destructured export or an enum of HTTP methods can still be listed. The coverage line counts the files left out and names the first three.
