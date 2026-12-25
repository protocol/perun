### Changed

- The CSRF map no longer stays silent when handlers are cleared only because a session cookie sets SameSite=Lax or Strict: it prints one LOW `csrf-samesite-only` row per repository at that cookie, with the handler count, the first handler and what still gets past. A CSRF layer, a token or an Origin check in the handler still clears it without a row.
