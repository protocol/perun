# shellcheck shell=bash
# The tool coverage page is current with the tool hub wiring (scripts/tool_catalog.py).
python3 scripts/tool_catalog.py --check
python3 scripts/test_tool_catalog.py
