# The usual spellings of email, phone and date-of-birth names in perun.{js,py,go}.log-sensitive (string keys, optional members, prefixed fields), with healthy files; live when semgrep is installed, SKIP otherwise.
python3 -I scripts/test_semgrep_log_spellings.py
