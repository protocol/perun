### Added

- `post_deploy_check.py` (agentic-delivery) runs G9 after a deploy: it GETs the declared health and smoke URLs, and on a failure runs the declared rollback argv (no shell, with a timeout). Exit 0 all pass, 1 failed and rolled back (or `platform_rollback`, verify and report only), 3 rollback failed, 2 config missing or invalid. `scripts/test_post_deploy_check.py` covers each case against a local stub server.
- size-budget-raise: .claude/skills/agentic-delivery/SKILL.md 7770→7803 one G9 row route to the script
