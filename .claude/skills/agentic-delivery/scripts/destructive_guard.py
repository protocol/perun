#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=deny destructive host commands before they run (best effort; the OS sandbox is the boundary), review=2027-01-30
"""PreToolUse(Bash) hook entry: runs `destructive_guard_core.py`, which holds all of the guard logic and its documentation.

Python never caches bytecode for the script it is started on, so a 2000-line hook script was recompiled on every tool
call. This stub is tiny, and it runs the core's code object from the `__pycache__` bytecode cache next to it (compiled
on the first call, reused after). The code is executed in this module's own namespace, so `import destructive_guard`,
`check`, `main`, and patching a name such as `TIMEOUT` behave exactly as before. Limit: when the skills directory is
read-only, or `PYTHONDONTWRITEBYTECODE` is set, no cache file is written and each call compiles the core again (as before).
Fail closed, because any exit code but 2 lets the command run: a core that is missing or does not compile exits 2
("could not load"), and a crash inside the core's `main()` exits 2 ("guard crashed").
"""
import os
import sys

_script = __name__ == "__main__"
try:
    from importlib.machinery import SourceFileLoader
    _core = SourceFileLoader("destructive_guard_core", os.path.join(os.path.dirname(os.path.abspath(__file__)), "destructive_guard_core.py"))
    if _script:
        __name__ = "destructive_guard_core"  # the core's own `__main__` block must not run here: this stub runs main() below
    try:
        try:
            exec(_core.get_code(_core.name), globals())
        except (EOFError, ValueError, TypeError):  # half a cache file (of the core or of shell_text.py), left by a full disk (Python 3.11 and older), would refuse every command from now on
            from importlib.util import cache_from_source
            for _p in (_core.path, os.path.join(os.path.dirname(_core.path), "shell_text.py")):
                if os.path.exists(cache_from_source(_p)):
                    os.truncate(cache_from_source(_p), 0)  # Python takes an empty cache as missing and writes it again
            exec(_core.get_code(_core.name), globals())
    finally:
        if _script:
            __name__ = "__main__"
except BaseException as e:
    if not _script:
        raise
    print(f"Blocked: destructive guard could not load ({type(e).__name__}), so the command was not vetted. It needs destructive_guard_core.py and shell_text.py beside it ({e}): if this comes again, re-run Perun's install.sh in a terminal.", file=sys.stderr)
    sys.exit(2)

if _script:
    try:
        _rc = main()  # noqa: F821 (defined by the core executed above)
    except SystemExit as e:
        _rc = e.code
    except BaseException as e:
        print(f"Blocked: destructive guard crashed ({type(e).__name__}), so the command was not vetted.", file=sys.stderr)
        _rc = 2
    if _rc != 0:
        try:  # record that the rail fired; this never changes the verdict
            import rail_log
            rail_log.fired("destructive_guard")
        except Exception:
            pass
    sys.exit(_rc if _rc in (0, 2) else 2)  # Claude Code allows on any exit but 2, so every failure blocks
