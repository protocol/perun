# review_checks.sh: a refused download of the pack ends the wait, the YAML for a semgrep that does not take JSON, no plain download with SEMGREP_URL or SEMGREP_APP_TOKEN set (stub semgrep and curl).
python3 scripts/test_semgrep_rules_fallback.py
