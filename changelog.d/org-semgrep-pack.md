### Changed

- Org and offline review runs use the cached `p/default` semgrep pack when there is one and never download it. Without a
  cache, one `not-checked` row names the pack. An org audit ignores an inherited `REVIEW_SEMGREP_CONFIG`.
- The pack rule `javascript.lang.security.audit.unsafe-formatstring.unsafe-formatstring` is left out: all 8 of its rows in a 25-row sample of pack rows were noise. With `REVIEW_SEMGREP_CONFIG` set, a notice line says so when it is left out.
