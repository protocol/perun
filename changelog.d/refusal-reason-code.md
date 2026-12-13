### Changed
- agentic-delivery: the incident-response triage step now requires every refusal branch to log a structured reason code, with a size-matching fallback (a pattern used once) for refusals that logged none. New eval `refusal-without-logged-reason-triage`.
size-budget-raise: .claude/skills/agentic-delivery/references/incident-response.md 13514→14185 refusal reason-code rule and fallback
