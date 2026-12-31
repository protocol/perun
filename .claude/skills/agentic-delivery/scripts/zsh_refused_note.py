#!/usr/bin/env python3
"""zsh_refused_note.py - PostToolUse (Bash) note, printed by lane_cap.py, when zsh refused an unquoted pattern, so the command never ran (#2803).

zsh stops a command whose pattern matches no file. Behind a pipe or `||` the call still counts as success and the empty
result reads as "nothing found". Stdin: the hook payload. When the output holds zsh's own `no matches found: X` line and X
(or its last path part) stands in the command, prints one additionalContext line. Never blocks: always exit 0; a payload it
cannot read prints nothing. A log line that only quotes the error stays silent unless the command names the same pattern.
"""
import json
import re
import sys

LINE = re.compile(r"^(?:\(eval\)|zsh):\d+: no matches found: (.+?)\r?$", re.M)


def note(payload):
    """The context line for a PostToolUse payload, or None when no pattern of this command was refused."""
    if payload.get("tool_name") != "Bash":
        return None
    command = str(payload["tool_input"]["command"])
    out = payload.get("tool_response")
    text = "\n".join(str(v) for v in (out.values() if isinstance(out, dict) else [out]))
    for pattern in LINE.findall(text):
        if pattern in command or pattern.rsplit("/", 1)[-1] and pattern.rsplit("/", 1)[-1] in command:
            return (f"zsh refused `{pattern}`: that command never ran, so an empty result or a count of 0 is void. "
                    "Quote the pattern and run it again.")
    return None


def main():
    """Read the payload from stdin and print the hook's JSON answer, if any. Returns 0 in every case."""
    try:
        said = note(json.load(sys.stdin))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return 0
    if said:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": said}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
