### Changed
- A writing route whose only sign-in evidence is a Fastify root hook is now a MED lead (`auth-unproven` in the review hub), not an INFO row. The scan does not evaluate the hook's conditions, so a hook that only blocks one IP address or checks the `Origin` header also reads `auth=root-hook`. Read each `addHook` once.
- The label stays `root-hook`, GET rows stay INFO and no HIGH row changes. A full scan shows one lead for all such routes; a diff review shows one per writing route that is new or newly rests on such a hook.
