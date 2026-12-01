# Registers the rate_window_check.py and measure_preflight.py --check-rows tests with CI (see the "Per-PR tests" step in ci.yml).
python3 -I scripts/test_rate_window_check.py
python3 -I scripts/test_measure_rows.py
