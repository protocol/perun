# Email, phone and date-of-birth names reaching a log sink (perun.{js,py,go}.log-sensitive), with clean look-alike names; live when semgrep is installed, SKIP otherwise.
python3 -I scripts/test_semgrep_log_pii.py
