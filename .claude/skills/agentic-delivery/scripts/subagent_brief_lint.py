#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=stop a subagent brief that names a tool the lane does not have, review=2027-01-30
"""PreToolUse(Agent|Task) hook: stop a subagent brief that tells the lane to use a tool it does not have.

A lane told to "use the Monitor tool" or "call the bash tool" burns turns on `No such tool` errors (166 dead turns in
one heavy-use audit: Monitor absent in subagents, the shell tool is `Bash`, not `bash`). Reads the hook JSON on stdin
(`tool_input.prompt`, optional `subagent_type`) and flags:
- a tool in the dead set (`PERUN_BRIEF_DEAD_TOOLS`, default `Monitor`) named in the brief as a tool (`Monitor tool`,
  `use Monitor`, `the Monitor`), unless `.claude/agents/<subagent_type>.md` lists it in its `tools:` frontmatter;
- a lowercase built-in tool name used as a tool name (`bash tool`, `the read tool`, `tool: grep`); the real names are
  `Bash`, `Read`, `Edit`, `Write`, `Grep`, `Glob`. Prose such as "a bash script" or "bash -c" is not flagged.

A brief with none of those also gets advice lines (`ADVICE`: added context, exit 0, never a block): a wait for a
clock time or another run without saying it must not wait in the background; a new endpoint, script, page or check without the
`exists already? <pattern> -> <hits>` line; clean-up work that does not ask for a proven list only.

Default: ADVISORY, not a hard gate. Exit 2 with the fix on stderr, ONCE per distinct brief (a stamp in
`$XDG_CACHE_HOME/perun/brief-lint/`, default `~/.cache`); resending the same brief unchanged passes by design, so the
guard cannot wedge a session. `BRIEF_LINT_MODE=warn` prints
PreToolUse `additionalContext` instead and never blocks. Unparseable stdin, another tool or no prompt -> silent exit 0.
Side effects: one empty stamp file per blocked brief.
Known limit: it sees only the brief text, not the lane's real tool list; a tool the host removes elsewhere is not known.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

LOWER = re.compile(r"(?<![\w/.-])(bash|read|edit|write|grep|glob)(?:`|\")?\s+tool\b|\btool[:=\s]+[`\"']?(bash|read|edit|write|grep|glob)\b(?![\w.-])|\b(?i:call|use|run|invoke)\s+`(bash|read|edit|write|grep|glob)`")


# A verb counts as an order only at the start of a brief, sentence, clause or list item, so "fails to delete",
# "no need to add" and "don't add" are not orders.
ORDER = r"(?:^\s*(?:[-*]\s+)?|[.!?:;,\n]\s*(?:[-*]\s+)?|\b(?:and|then|please)\s+)"
CLOCK = r"(?:about\s+)?\d{1,2}:\d{2}\b"
THEN = r"[^.?\n]{0,30}?,\s*(?:then\s+)?(?:run|start|begin|rebase|test|measure|merge|build)\b"
# Advice rules: (the brief asks for this, unless it already says this, the line to add). Text in "double quotes" is
# someone's words, not a request, and is not matched.
ADVICE = (
    (r"\b(?:not before|wait(?:ing)? (?:until|for))\s+" + CLOCK
     + "|" + ORDER + r"(?:run|start|begin)\b[^.\n]{0,40}?\b(?:after|at)\s+" + CLOCK
     + r"|\bafter\s+" + CLOCK + r",?\s+(?:run|start|begin)\b"
     r"|\bwait(?:ing)? (?:for|until)\s+(?:the\s+)?(?:other|another|his|their|release)\b[^.\n]{0,40}?"
     r"\b(?:end(?:s|ed)?|finish(?:es|ed)?|over|done|merged)\b"
     r"|\b(?:when|once|after)\s+(?:the\s+)?(?:(?:other|another|his|their)\b[^.\n]{0,40}?)?(?:release )?"
     r"\b(?:run|release|session|lane)\b[^.\n]{0,30}?\b(?:end(?:s|ed)?|finish(?:es|ed)?|over|done|merged)\b" + THEN,
     r"(?:no|never|do not|don't)\s+(?:wait|sleep|job)[^.\n]{0,40}background|name the open step|(?:do not|don't|never) wait",
     'the brief waits for a time or another run; add "no wait in the background: hand in and name the open step"'),
    (ORDER + r"(?:add|build|create|implement|write)\s+(?:a|an|one|the new|a new)\s+(?:(?!(?:test|null)\b)[\w-]+\s+){0,2}?"
     r"(?:endpoint|script|page|check)\b(?!\s+(?:plan|of)\b)",
     r"exists already\?[^\n]*(?:->|\u2192)",
     'the brief asks to build something; add "exists already? <search pattern> -> <hits>, source read at <time>"'),
    (ORDER + r"(?:(?:clean(?:\s|-)?up|free up)\s+(?:the\s+)?(?:disk|branches|worktrees|clones|copies)\b"
     r"|(?:delete|prune|remove|clear out)\s+(?:(?:the|all)\s+)?(?:old|stale|merged|orphaned|leftover|finished)\s+(?:[\w-]+\s+)?(?:branches|worktrees|clones|copies)\b)",
     r"proven list|delete nothing|change nothing|read[- ]only|list only|(?:person|owner|user) clears",
     'the brief asks for clean-up; ask for a proven list only (each item with why it is safe), the person clears'),
)


def advice(prompt):
    text = re.sub(r'"[^"\n]*"', '""', prompt)
    return [line for asks, says, line in ADVICE if re.search(asks, text, re.I) and not re.search(says, prompt, re.I)]


def _context(msg):
    try:  # record that the rail fired; this never changes the verdict
        import rail_log
        rail_log.fired("subagent_brief_lint", "said")
    except Exception:
        pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": msg}}))


def _allowed(agent_type):
    """Tool names from the `tools:` frontmatter of .claude/agents/<type>.md, or set() when unknown."""
    if not re.fullmatch(r"[\w.-]+", agent_type or ""):
        return set()
    p = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".") / ".claude/agents" / f"{agent_type}.md"
    try:
        m = re.search(r"^tools:\s*(.+)$", p.read_text().split("---")[1], re.M)
    except (OSError, ValueError, IndexError):  # ValueError covers a non-UTF-8 agent file
        return set()
    return {t.strip() for t in m.group(1).split(",")} if m else set()


def problems(prompt, agent_type=""):
    out = []
    dead = [t for t in (os.environ.get("PERUN_BRIEF_DEAD_TOOLS") or "Monitor").split(",") if t.strip()]
    allowed = _allowed(agent_type)
    for t in dead:
        t = t.strip()
        if t not in allowed and re.search(rf"\b(?:use|call|invoke|run|with|the|via)\s+(?:the\s+)?`?{re.escape(t)}`?\b|\b{re.escape(t)}\s+tool\b", prompt):
            out.append(f"`{t}` is not available to this lane (`No such tool`); tell it to run a detached job with `Bash` and read the log, or wait for the completion notice")
    for m in LOWER.finditer(prompt):
        n = next(g for g in m.groups() if g)
        out.append(f"tool names are case-sensitive: `{n.capitalize()}`, not `{n}`")
    return out


def main():
    try:
        data = json.load(sys.stdin)
        ti = data.get("tool_input") or {}
        prompt = ti.get("prompt")
    except (ValueError, AttributeError):
        return 0
    if data.get("tool_name") not in ("Agent", "Task") or not isinstance(prompt, str) or not prompt:
        return 0
    found = problems(prompt, ti.get("subagent_type") or "")
    if not found:
        lines = advice(prompt)
        if lines:
            _context("Subagent brief advice (nothing is blocked): " + "; ".join(lines) + ".")
        return 0
    msg = "Subagent brief names tools the lane lacks: " + "; ".join(dict.fromkeys(found)) + ". Fix the brief."
    if os.environ.get("BRIEF_LINT_MODE") == "warn":
        _context(msg)
        return 0
    try:
        d = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "perun" / "brief-lint"
        stamp = d / hashlib.sha256(prompt.encode()).hexdigest()[:32]
        if stamp.exists():
            return 0
        d.mkdir(parents=True, exist_ok=True)
        stamp.touch()
    except OSError:
        return 0
    print(msg + " Resending the same brief unchanged will pass.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    rc = main()
    if rc == 2:
        try:  # record that the rail fired; this never changes the verdict
            import rail_log
            rail_log.fired("subagent_brief_lint")
        except Exception:
            pass
    sys.exit(rc)
