# Every identity name of perun.{js,py}.idor-no-identity still clears its handler, and the slow metavariable form stays out (live when semgrep is installed, SKIP otherwise).
python3 -I scripts/test_semgrep_idor_identity.py
