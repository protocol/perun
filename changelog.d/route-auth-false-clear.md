### Fixed
- The route map no longer reads a route as protected because of a captcha, logging, cache, feature-flag or webhook-payload check, told by the name of the check or of the object it is called on (`captchaService.verify`).
- A session read by a page no longer covers an inline `"use server"` action inside it.

### Changed
- Handlers behind an imported wrapper, an unknown `verify*` call or an unknown NestJS guard are printed as one row per helper name. A changing handler behind an imported wrapper is HIGH until you check the wrapper once.
- `review_checks.sh --full` reports the new MED rows as `auth-unproven` rows whose message starts with `lead:`.

### Added
- Inline `"use server"` actions and FastAPI `api_route` are judged.
- One not-checked row per framework the route map cannot judge (Koa `router.del`, object-form or chained `.route`, tRPC, GraphQL, Remix, SvelteKit, Flask `add_url_rule`, Rails, ASP.NET).
- `--privileged` accepts an `assertCan...` call that is handed the requester as an ownership check.
