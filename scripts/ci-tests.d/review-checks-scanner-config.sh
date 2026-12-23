# review_checks.sh scanner configuration (bundled rules plus repository rules, suppression comments, ruff and zizmor configuration); real scanners where installed, else SKIP.
command -v semgrep >/dev/null || unset REQUIRE_SEMGREP # absent semgrep SKIPs here; the real-hub job runs this test with REQUIRE_SEMGREP=1 itself
python3 scripts/test_review_checks_scanner_config_live.py
