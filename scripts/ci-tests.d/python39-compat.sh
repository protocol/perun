# Registers scripts/test_python39_compat.py with CI (#2558).
python3 scripts/test_python39_compat.py
! command -v ruff >/dev/null || ruff check --isolated --no-cache --target-version py39 --select E9 .claude/skills
