#!/usr/bin/env python3
"""Runs scripts/test-review-checks-scanner-config.sh under the live semgrep runner.

The runner's wiring test records the Python files it starts, so the shell test is reached through this file.
"""
# semgrep-live-test
import subprocess
import sys
from pathlib import Path

sys.exit(subprocess.run(["bash", str(Path(__file__).with_name("test-review-checks-scanner-config.sh"))]).returncode)
