# review_checks.sh hands semgrep its rules as JSON: same ids, the pack read anew by every scan, YAML again on any error (stub semgrep).
python3 scripts/test_semgrep_rules_json.py
