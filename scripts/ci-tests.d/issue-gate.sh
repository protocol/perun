# Registers the issue-intake gate test with CI (see the "Per-PR tests" step in ci.yml).
python3 scripts/test_issue_gate.py
python3 scripts/test_issue_gate_confirm.py
