#!/usr/bin/env python3
"""agent_workflow_injection.py - lead-finder for AI agents that text written by others can steer: GitHub Actions workflows and agent start files.

Usage: python3 -I agent_workflow_injection.py [--relevant] < paths   (paths on stdin, one per line)
--relevant prints the paths worth scanning (workflows, command and agent files, files with an agent start, files that cannot be read) and no rows.

Workflows (a YAML file with `jobs:`)

An agent step is a `uses:` of a known AI-agent action (Claude Code, Codex, Gemini CLI, Copilot) or a `run:` that starts one of those CLIs
(`claude -p`, also with flags before it, `codex exec`, `gemini -p`, `copilot -p`). Rows, TSV `file<TAB>line<TAB>rule<TAB>message`, report-only, stdlib only:
- agent-untrusted-input: the agent step's `with:`/`env:`/`run:` interpolates text an outsider writes (issue, PR or comment title/body,
  head branch name, head commit message, workflow_run head branch or commit message), also through job- or workflow-level `env:`. That text becomes part of the agent's prompt. The message says whether the job holds write
  permissions, has no `permissions:` block (default token) or has secrets in scope: the blast radius if the agent is steered.
- agent-head-checkout: a job with an agent step checks out the pull-request head (`actions/checkout` ref, `gh pr checkout`, `git fetch ... pull/N/head`) in a workflow triggered by
  pull_request_target, issue_comment or workflow_run: attacker files (CLAUDE.md, AGENTS.md, config) then steer a privileged agent.
- agent-broad-tools: the agent step turns off its sandbox or approval (--dangerously-skip-permissions, --yolo, danger-full-access,
  safety-strategy unsafe), allows an unrestricted Bash tool, or lets any user or bot trigger it (allowed_non_write_users / allowed_bots "*").
- not-checked: a file that could not be read, is larger than 1 MB, is a binary plist, or is Python that does not parse.

Agent start files (all other files)
- command and agent files: *.md under .claude/commands, .claude/agents, .claude/routines, .cursor/commands, and under commands/ or agents/
  beside a .claude-plugin folder. The tool list is the `allowed-tools:` or `tools:` entry at the head of the file.
- schedules: crontab files, launchd *.plist with a start time, systemd *.service that has a *.timer of the same name, Kubernetes CronJob.
- scripts with an agent start: shell, Python, JavaScript, TypeScript, Makefile, package.json scripts; shell form (`claude -p`) and list form
  (`["claude", "-p"]`, `spawn("codex", ["exec"])`). The tool list is --allowedTools, --tools or --disallowedTools at the start.
Three facts are read: text of others (gh issue view/list, gh pr view/diff/checkout, gh api .../comments, a fetched web page, mail or chat
messages; not $ARGUMENTS), rights (approval or sandbox off, open Bash/Write/Edit, git push, gh pr merge, gh release create, npm publish) and
a missing tool list. One row per start (per command or agent file), the first kind wins:
- agent-file-untrusted-input: text of others and rights.
- agent-file-no-tool-list: text of others and no tool list.
No row when the list only reads. Codex has no tool list, so `--sandbox read-only` counts as one.
Limits: text that arrives through a file or variable from another script, and the tools of MCP servers, are not followed. A start whose program
name or prompt flag sits in a variable, or that runs through a wrapper such as bunx, flock or docker run, is missed. A disallowedTools: line at the head of an agent file, a tool list held in an
array and Python flags joined with + are not read and can give a no-tool-list row by mistake. `allowed-tools` pre-approves tools and the user's own settings may allow more. All rows are leads.

Not covered in workflows: text the agent fetches itself at run time, reusable workflows and composite actions, YAML anchors.
Line-based, not a YAML parser: a lead, confirm it in the file. zizmor covers generic script injection and pull_request_target; this adds the agent view.
"""
import ast
import json
import os
import re
import sys
import warnings

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # `python3 -I` leaves the script folder out
from dep_risk import redact  # noqa: E402

AGENT_USES = re.compile(r"uses:\s*['\"]?(anthropics/claude-code(-base)?-action|anthropics/claude-code-security-review|openai/codex-action|"
                        r"google-github-actions/run-gemini-cli|github/copilot[\w./-]*)", re.I)
AGENT_RUN = re.compile(r"\b(claude(-code)?\s+(?:[^\n]*?\s)?(-p|--print)\b|codex\s+(?:[^\n]*?\s)?exec\b|gemini\s+(?:[^\n]*?\s)?(-p|--prompt)\b|copilot\s+(?:[^\n]*?\s)?(-p|--prompt)\b)")
UNTRUSTED = re.compile(r"\$\{\{[^}]*(github\.event\.(issue|pull_request|comment|review|review_comment|discussion)\.(?!base\.)(\w+\.)*(title|body|ref|label)\b|"
                       r"github\.head_ref|github\.event\.head_commit\.message|github\.event\.workflow_run\.(head_branch|head_commit\.message)\b)[^}]*\}\}")
BROAD = re.compile(r"--dangerously-skip-permissions|--dangerously-bypass-approvals-and-sandbox|--yolo\b|danger-full-access|safety-strategy:\s*['\"]?unsafe|"
                   r"\bBash\(\*{1,2}(:\*)?\)|allowed_(non_write_users|bots):\s*['\"]?\*", re.I)
ALLOWED = re.compile(r"(?<![A-Za-z])allowed_?tools", re.I)  # a tool list may continue on the next lines of a `claude_args: |` block
BASH = re.compile(r"[\s:=,'\"]Bash(?![\w(])")
KEYLINE = re.compile(r"\s*([\w-]+:\s|-)")
HEAD_REPO = re.compile(r"repository:\s*[^\n]*(\.head\.repo|head_repository|pull_request\.head)")  # a fork checkout, even with ref: main
TRIGGER = re.compile(r"\b(pull_request_target|issue_comment|workflow_run)\b")
HEAD_REF = re.compile(r"ref:\s*['\"]?[^\n]*(pull_request\.head|head_ref|refs/pull/|workflow_run\.head)")
HEAD_CLI = re.compile(r"\bgh\s+pr\s+checkout\b|\bgit\s+fetch\b[^\n]*\bpull/[^\n]*?/(head|merge)\b|\bgit\s+(checkout|switch)\b[^\n]*(head_ref|pull_request\.head)")
WRITE = re.compile(r"(^|\s)(permissions:\s*write-all|[\w-]+:\s*write)\s*$", re.M)
SECRET = re.compile(r"secrets\.(?!GITHUB_TOKEN\b)\w+")


def logical(lines, a, b):
    """(first line index, text) of each logical line in lines[a:b]: a trailing backslash joins the next line (a shell continuation)."""
    out, i = [], a
    while i < b:
        j, t = i, lines[i]
        while t.rstrip().endswith("\\") and j + 1 < b:
            j += 1
            t = t.rstrip()[:-1] + " " + lines[j].strip()
        out.append((i, t))
        i = j + 1
    return out


def indent(s):
    return len(s) - len(s.lstrip())


def blocks(lines, start, end, key_re):
    """Sub-blocks of lines[start:end]: each begins at a line matching key_re at the first matching indent and runs to the next one."""
    out, ind, cur = [], None, None
    for i in range(start, end):
        s = lines[i]
        if not s.strip() or s.lstrip().startswith("#"):
            continue
        m = key_re.match(s)
        if m and (ind is None or indent(s) == ind):
            ind = indent(s)
            cur = [i, i + 1]
            out.append(cur)
        elif cur and indent(s) > (ind if ind is not None else 0):
            cur[1] = i + 1
        elif cur and ind is not None and indent(s) <= ind:
            cur = None
    return out


def scan(path, text):
    lines = text.splitlines()
    rows, seen = [], set()  # seen: one row per (line, rule) even when several agent jobs share a workflow-level line
    jobs_at = next((i for i, s in enumerate(lines) if re.match(r"jobs:\s*$", s)), None)
    if jobs_at is None:
        return rows
    head = "\n".join(lines[:jobs_at])
    risky = bool(TRIGGER.search(head))
    wf_write = bool(WRITE.search(head))
    has_perms = bool(re.search(r"^permissions:", head, re.M))
    for js, je in blocks(lines, jobs_at + 1, len(lines), re.compile(r"\s*[\w-]+:\s*$")):
        job = "\n".join(lines[js:je])
        steps_at = next((i for i in range(js, je) if re.match(r"\s*steps:\s*$", lines[i])), None)
        if steps_at is None:
            continue
        steps = [(a, b) for a, b in blocks(lines, steps_at + 1, je, re.compile(r"\s*-\s"))]
        body = lambda a, b: "\n".join(l for l in lines[a:b] if not l.lstrip().startswith("#"))  # noqa: E731
        agents = [(a, b) for a, b in steps if AGENT_USES.search(body(a, b)) or any(AGENT_RUN.search(t) for _, t in logical(lines, a, b) if not t.lstrip().startswith("#"))]
        if not agents:
            continue
        jperm = re.search(r"^\s*permissions:", "\n".join(lines[js:steps_at]), re.M)
        if WRITE.search("\n".join(lines[js:steps_at])) or (not jperm and wf_write):
            reach = "the job holds write permissions (a fork pull_request run still gets a read-only token)"
        elif not jperm and not has_perms:
            reach = "the job has no permissions block (default token)"
        else:
            reach = "the job's token is read-only"
        if SECRET.search(job):
            reach += " and secrets are in scope"
        live = lambda i: not lines[i].lstrip().startswith("#")  # noqa: E731

        def untrusted(i):
            m = UNTRUSTED.search(lines[i])
            if m and live(i) and (i, "u") not in seen:
                seen.add((i, "u"))
                rows.append((path, i + 1, "agent-untrusted-input", f"outsider-written text `{redact(m.group(0))[:60]}` reaches an AI-agent step; {reach}. "
                             "Pass it as data (file or env) the prompt names, never inline, and cut the token and secrets to what the agent needs"))

        def broad(i, what):
            if (i, "b") in seen:
                return
            seen.add((i, "b"))
            rows.append((path, i + 1, "agent-broad-tools", f"agent step uses `{redact(what)[:50]}`: sandbox or approval off, or an unrestricted tool or trigger; {reach}. "
                         "Allow named tools only and keep the trigger to repo writers"))

        for a, b in agents:
            for i in range(a, b):
                untrusted(i)
                if not live(i):
                    continue
                m = BROAD.search(lines[i])
                if m:
                    broad(i, m.group(0))
                elif ALLOWED.search(lines[i]):
                    j = i + 1
                    while j < b and live(j) and not KEYLINE.match(lines[j]):
                        j += 1
                    m = BASH.search(re.sub(r"(?i)disallowed_?tools\W+(\"[^\"]*\"|'[^']*'|\S+)", "", "\n".join(lines[i:j])))
                    if m:
                        broad(i, "allowedTools ... Bash")
        # job- and workflow-level env: reaches every step, so it reaches the agent
        for lo, hi in ((0, jobs_at), (js, steps_at)):
            for i in range(lo, hi):
                k = i - 1
                while k >= lo and (not lines[k].strip() or indent(lines[k]) >= indent(lines[i])):
                    k -= 1
                if k >= lo and re.match(r"\s*env:\s*$", lines[k]):
                    untrusted(i)
        if risky:
            for a, b in steps:
                co = re.search(r"uses:\s*['\"]?actions/checkout", body(a, b))
                for i, t in logical(lines, a, b):
                    if t.lstrip().startswith("#") or (i, "h") in seen:
                        continue
                    if (co and (HEAD_REF.search(t) or HEAD_REPO.search(t))) or HEAD_CLI.search(t):
                        seen.add((i, "h"))
                        rows.append((path, i + 1, "agent-head-checkout", "pull-request head checked out in a pull_request_target/issue_comment/workflow_run "
                                     f"job that runs an AI-agent step; {reach}. Attacker files (CLAUDE.md, AGENTS.md, config) steer the agent: check out the base, or run the agent unprivileged"))
    return rows


# ---- agent start files (command files, schedules, scripts) ----
MAX_BYTES = 1_000_000
AGENT_DIR = re.compile(r"(^|/)(\.claude/(commands|agents|routines)|\.cursor/commands)/.+\.md$")
PLUGIN_DIR = re.compile(r"^(.*?/)??(commands|agents)/.+\.md$")
CRONTAB = re.compile(r"(^|/)(crontab(\.[\w-]+)?|[\w.-]+\.(cron|crontab))$|(^|/)cron\.d/[^/.]+$")
SHELL_EXT = (".sh", ".bash", ".zsh")
JS_EXT = (".js", ".cjs", ".mjs", ".jsx", ".ts", ".cts", ".mts", ".tsx")
NAMES = r"(?:claude|codex|gemini|copilot)"
OTHERS = re.compile(r"\b(gh\s+issue\s+(?:view|list)|gh\s+pr\s+(?:view|diff|checkout))\b|\b(gh\s+api)\b(?![^\n|;]*?\s(?:-[fF]|--field|--raw-field|(?:-X|--method)[\s=]*(?:POST|PUT|PATCH|DELETE))\b)[^\n|;]*?/comments\b|"
                    r"\b(curl|wget)\b(?![^\n|;]*?(?:\s(?:-X|--request)[\s=]*(?:POST|PUT)|\s-d\s|\s--data|(?:>|\s-o|\s--output)\s*/dev/null|\|\s*(?:sudo\s+)?(?:ba)?sh\b))[^\n|;]*?https?://(?!localhost|127\.|0\.0\.0\.0)|\b(WebFetch)\b|\b(requests\.get|urlopen|fetch)\((?=\s*[f\"'`])|"
                    r"(?i:\b(?:fetch|read|open|visit)\s+(?:the |this |that |each |every |a )?(web ?page|URL)s?\b)|"
                    r"(?i:\b(?:read|fetch|check|triage|summari[sz]e|answer|reply to)\b[^.\n]{0,40}?\b(e-?mails?|inbox|(?:slack|chat|discord) messages?)\b)")
NEGATED = re.compile(r"(?i)\b(no|not|never|don't|cannot|without)\b[^.,;:|&]{0,30}$")
FLAGS = re.compile(r"--dangerously-skip-permissions|--dangerously-bypass-approvals-and-sandbox|\bbypassPermissions\b|--yolo\b|--full-auto\b|\bdanger-full-access\b")
PUBLISH = re.compile(r"\b(git\s+push|gh\s+pr\s+merge|gh\s+release\s+create|npm\s+publish)\b")
TOOLS = r"""(?:"[^"\n]*"|'[^'\n]*'|(?:Bash\([^)\n]*\)|[^\s"',;|&<>()\]])+)"""
LIST_FLAG = re.compile(r"""(?<![\w-])--(allowed-?[Tt]ools|disallowed-?[Tt]ools|tools)(?![\w-])["']?((?:(?:\s*[=,]\s*|\s+)(?!["']?-)""" + TOOLS + r""")*)""")
READ_ONLY_BOX = re.compile(r"""(?<![\w-])(--sandbox|-s)["']?[\s=,]+["']?read-only\b""")
ENTRY = re.compile(r"(?:[^,\s()]|\([^)]*\))+")


def open_tool(entries):
    """(entry, what it allows) for the first list entry that is more than reading, else None."""
    for e in entries:
        e = e.strip("\"'[] ")
        if re.fullmatch(r"\*|default|Bash(\((\*|:\*)\))?|Bash\((python3?|bash|sh)[\s:]*\*\)", e):
            return e, "may run any command"
        if re.fullmatch(r"(Write|Edit)(\(\*{1,2}\))?", e):
            return e, "may change files"
        if re.match(r"Bash\(((git\s+push|gh\s+pr\s+merge|gh\s+release\s+create|npm\s+publish)\b|(git|gh|npm)[\s:]*\*)", e):
            return e, "may push or publish"
    return None


def first(rx, numbered):
    """(line, match) of the first match of rx in [(line, text)] that no negation on the same line precedes."""
    for n, t in numbered:
        for m in rx.finditer(t):
            if not NEGATED.search(t[:m.start()]):
                return n, m
    return None


def source_of(m):
    g = next(g for g in m.groups() if g)
    return "gh api comments" if g.startswith("gh") and g.endswith("api") else " ".join(g.split())


def flag_right(text):
    m = FLAGS.search(text)
    return (m.group(0), "may change files" if m.group(0) == "--full-auto" else "may run any command") if m else None


def row(path, line, subject, others, right, has_list):
    """The one row of a start, or None. others/right: (name, line) or (name, what, line)."""
    if right:
        return (path, line, "agent-file-untrusted-input", f"{subject} reads text that others write ({others[0]}, line {others[1]}) and {right[1]} "
                f"({right[0]}, line {right[2]}), so a comment can steer it. Give it a list of reading tools and do the writing in a second step that never sees that text.")
    if not has_list:
        return (path, line, "agent-file-no-tool-list", f"{subject} reads text that others write ({others[0]}, line {others[1]}) and names no tools, "
                "so it runs with all rights of the person who starts it.")
    return None


def doc_rows(path, lines):
    """A command or agent file: the whole body is the prompt."""
    end = 0
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), 0)
    entries, has_list, bypass = [], False, None
    for i in range(1, end):
        m = re.match(r"(allowed-tools|tools)\s*:(.*)$", lines[i])
        if m:
            has_list = True
            entries += [(e, i + 1) for e in ENTRY.findall(m.group(2).split(" #")[0].strip().strip("[]"))]
            j = i + 1
            while j < end and re.match(r"\s*-\s|\s+\S", lines[j]):
                entries += [(e, j + 1) for e in ENTRY.findall(lines[j].strip().lstrip("- ").strip("[],"))]
                j += 1
        if re.match(r"permissionMode\s*:\s*['\"]?bypassPermissions", lines[i]):
            bypass = ("bypassPermissions", "may run any command", i + 1)
    body = [(i + 1, lines[i]) for i in range(end + 1 if end else 0, len(lines))]
    found = first(OTHERS, body)
    if not found:
        return []
    right = bypass
    if has_list:
        for e, n in entries:
            o = open_tool([e])
            if o and not right:
                right = (f"{o[0]} in its tool list", o[1], n)
    elif not right:
        hit = first(FLAGS, body) or first(PUBLISH, body)
        if hit:
            right = (" ".join(hit[1].group(0).split()), (flag_right(hit[1].group(0)) or ("", "may push or publish"))[1], hit[0])
    kind = "routine" if "/routines/" in "/" + path else "agent" if re.search(r"(^|/)agents/", path) else "command"
    r = row(path, 1, f"this {kind}", (source_of(found[1]), found[0]), right, has_list)
    return [r] if r else []


def mask(t):
    """A shell line with comments cut and quoted text blanked, so a mention in a string or comment is not a start."""
    def blank(m):
        q = m.group(0)
        return q if "$(" in q or re.search(r"-l?c\s+$", m.string[:m.start()]) else q[0] + "_" * (len(q) - 2) + q[-1]
    t = re.sub(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", blank, t)
    return re.sub(r"(^|\s)#.*", r"\1", t)


AT_COMMAND = re.compile(r"(?:^|[|;&({`]|\$\(|(?<![\w-])(?:if|elif|while|until|!|then|do|else|exec|nohup|npx(?:\s+-\S+)*|time|xargs(?:\s+-\S+)*|env|sudo(?:\s+-\S+)*|timeout(?:\s+-[ks]\s+\S+)*\s+\S+|nice(?:\s+-n\s+\d+)?)\s|\s-l?c\s+[\"'])"
                        r"\s*(?:[A-Za-z_]\w*=(?:\"[^\"]*\"|'[^']*'|\$\([^)]*\)|\S*)\s+)*(?:[\"']?[\w./$~{}@-]*/)?$")
RUN_CALL = re.compile(r"\b(system|popen|run|call|check_output|check_call|Popen|exec|execSync|spawn|spawnSync|execa(?:Command)?)\s*\(|\$`")


def shell_start(t):
    m = mask(t)
    return any(AT_COMMAND.search(m[:x.start()]) for x in AGENT_RUN.finditer(m))


def open_quote(t):
    """True when a quoted text in t is not closed yet; quotes inside "$( )" are their own level, an apostrophe inside a word opens nothing."""
    level, i = [], 0
    while i < len(t):
        c, top = t[i], level[-1] if level else ""
        if top == "'":
            if c == "'":
                level.pop()
        elif c == "\\":
            i += 1
        elif c == '"':
            level.pop() if top == '"' else level.append(c)
        elif t.startswith("$(", i):
            level.append("(")
            i += 1
        elif top != '"':
            if c == ")" and top == "(":
                level.pop()
            elif c == "'" and not re.compile(r"(?i)(?<=[a-z])'(?:t|s|re|ll|ve|d|m)\b").match(t, i):
                level.append(c)
            elif c == "#" and (i == 0 or t[i - 1].isspace()):
                i = t.find("\n", i)
                if i < 0:
                    break
        i += 1
    return '"' in level or "'" in level


def argv(items):
    """An argument list as one shell line; the text after -c stays quoted, so it counts as a command."""
    return " ".join(f"'{x}'" if i and re.fullmatch(r"-l?c", items[i - 1]) else x for i, x in enumerate(items))


def shell_commands(numbered):
    """(line, command) per logical shell line: joins backslash and pipe continuations, skips here-document text."""
    out, buf, at, stop = [], "", 0, None
    for n, t in numbered:
        if stop:
            stop = None if t.strip() == stop else stop
            continue
        if t.lstrip().startswith("#"):
            continue
        at = at or n
        t = t.rstrip()
        h = re.search(r"(?<!<)<<-?\s*([\"']?)\\?([A-Za-z_][\w-]*)\1", t)
        if h and ("((" in t[:h.start()] or "$(" not in t[:h.start()] and mask(t)[h.start():h.start() + 2] != "<<"):
            h = None  # a shift, or only named inside a quoted text
        stop = h.group(2) if h and not re.search(r"\b(ba|z)?sh\b", t[:h.start()]) else None
        if t.endswith("\\") or t.endswith("|") or (len(buf) < 20_000 and open_quote(buf + t)):
            buf += t[:-1] + " " if t.endswith("\\") else t + "\n"
            continue
        out.append((at, buf + t))
        buf, at = "", 0
    if buf:
        out.append((at, buf))
    return out


def list_start(name, items):
    """True when items (the argument strings after the program name) make name a non-interactive agent run."""
    want = ("exec",) if name == "codex" else ("-p", "--print") if name == "claude" else ("-p", "--prompt")
    return any(i in want for i in items)


def py_parts(text):
    """(starts [(line, command text)], code lines [(line, text)]) of Python source: comments, docstrings and help strings are never starts."""
    with warnings.catch_warnings():  # the scanned file's own escape warnings are not ours to print
        warnings.simplefilter("ignore")
        tree = ast.parse(text)
    lines = text.splitlines()
    seg = lambda n: " ".join(l.strip() for l in lines[n.lineno - 1:n.end_lineno] if not l.lstrip().startswith("#"))  # noqa: E731
    stmts = [n for n in ast.walk(tree) if isinstance(n, ast.stmt) and not hasattr(n, "body")]
    scope = {}  # statement -> innermost function: the same name in two functions is two variables
    for d in ast.walk(tree):  # outer functions first
        if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope.update((x, d) for x in ast.walk(d) if isinstance(x, ast.stmt))
    names = {}  # variable -> statements that build it
    for s in stmts:
        targets = getattr(s, "targets", None) or [getattr(s, "target", None)]
        call = getattr(s, "value", None)
        if isinstance(s, ast.Expr) and isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in ("append", "extend"):
            targets = [call.func.value]
        for t in targets:
            if isinstance(t, ast.Name):
                names.setdefault(t.id, []).append(s)
    starts = []
    for n in ast.walk(tree):
        hit = False
        if isinstance(n, (ast.List, ast.Tuple)) and n.elts and isinstance(n.elts[0], ast.Constant) and isinstance(n.elts[0].value, str):
            name = n.elts[0].value.rsplit("/", 1)[-1]
            rest = [e.value for e in n.elts[1:] if isinstance(e, ast.Constant)]
            hit = bool(re.fullmatch(NAMES, name)) and (list_start(name, rest) or any(isinstance(e, ast.Starred) for e in n.elts))
        elif isinstance(n, ast.Call) and n.args and RUN_CALL.search(ast.unparse(n.func) + "("):
            a = n.args[0]
            parts = a.values if isinstance(a, ast.JoinedStr) else [a]
            cmd = "".join(p.value if isinstance(p, ast.Constant) and isinstance(p.value, str) else "X" for p in parts)
            hit = shell_start(cmd)
        if hit:
            own = min((s for s in stmts if s.lineno <= n.lineno and n.end_lineno <= s.end_lineno), key=lambda s: s.end_lineno - s.lineno, default=n)
            used = {x.id for x in ast.walk(own) if isinstance(x, ast.Name)}
            more = [seg(s) for v in sorted(used) for s in names.get(v, []) if s is not own and scope.get(s) in (None, scope.get(own))]
            starts.append((n.lineno, " ".join([seg(own), *more])))
    docs = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            docs.update(range(n.lineno, n.end_lineno + 1))
    code = [(i + 1, l) for i, l in enumerate(lines) if i + 1 not in docs and not l.lstrip().startswith("#") and "help=" not in l]
    return starts, code


def js_parts(text):
    """The same pair for JavaScript and TypeScript, line based: comment lines and block comments are dropped."""
    text = re.sub(r"(?ms)^\s*/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text)
    lines = [re.sub(r"^\s*//.*|\s//\s.*", "", l) for l in text.splitlines()]
    src = "\n".join(lines)
    at = lambda i: src.count("\n", 0, i) + 1  # noqa: E731
    starts = []
    form = rf"""(\[\s*|\b(?:spawn|spawnSync|execFile|execFileSync|execa)\s*\(\s*)["'](?:[\w./-]*/)?({NAMES})["']\s*,\s*(\[)?"""
    for m in re.finditer(form, src):
        end = src.find("]", m.end())
        items = re.findall(r"""["']([^"'\n]*)["']""", src[m.end():end if end >= 0 else m.end() + 500])
        if list_start(m.group(2), items):
            tail = src.find(";", m.start())
            starts.append((at(m.start()), src[m.start():tail if 0 <= tail - m.start() < 1500 else m.start() + 500].replace("\n", " ")))
    for c in re.finditer(r"(?:\b(?:exec|execSync|execaCommand)\s*\(\s*|\$)([\"'`])(.*)", src):
        if shell_start(c.group(2)):
            starts.append((at(c.start(1)), c.group(2)))
    return starts, [(i + 1, l) for i, l in enumerate(lines)]


def shebang(text):
    m = re.match(r"#!.*?\b(ba|z|da)?(sh|python3?|node)\b", text)
    return {"sh": ".sh", "node": ".js"}.get(m.group(2), ".py") if m else ""


def parts(path, text):
    """(starts, code lines) by file kind; ([], []) for a kind that cannot start an agent."""
    base = os.path.basename(path)
    ext = os.path.splitext(base)[1] or shebang(text)
    lines = text.splitlines()
    numbered = list(enumerate(lines, 1))
    code = [(n, t) for n, t in numbered if not t.lstrip().startswith("#")]
    if CRONTAB.search(path):
        cmds = [(n, re.sub(rf"^\s*(@\w+|(\S+\s+){{5}})\s*((?!{NAMES}\b)[a-z_][\w-]*\s+(?=\S*{NAMES}\b))?", "", t)) for n, t in code]
    elif base == "package.json":
        scripts = json.loads(text)
        scripts = scripts.get("scripts") if isinstance(scripts, dict) else None
        cmds = [(next((n for n, t in numbered if json.dumps(k) in t), 1), v) for k, v in (scripts or {}).items() if isinstance(v, str)]
        code = cmds
    elif ext == ".plist":
        m = re.search(r"<key>Program(Arguments)?</key>\s*(<array>.*?</array>|<string>.*?</string>)", text, re.S)
        if not m or not re.search(r"<key>(StartInterval|StartCalendarInterval)</key>", text):
            return [], []
        n = text.count("\n", 0, m.start()) + 1
        cmds = [(n, argv(re.findall(r"<string>(.*?)</string>", m.group(2), re.S)).replace("&amp;", "&").replace("&quot;", '"').replace("\n", " "))]
        code = cmds
    elif ext == ".service":
        if not os.path.isfile(os.path.splitext(path)[0] + ".timer"):
            return [], []
        cmds = [(n, re.sub(r"^\s*Exec\w+=[-@+!:]*", "", t)) for n, t in shell_commands(code) if re.match(r"\s*Exec\w+=", t)]
    elif ext in (".yml", ".yaml"):
        if not re.search(r"(?m)^kind:\s*['\"]?CronJob\b", text):
            return [], []
        flat = [(n, re.sub(r"^\s*(-\s+)?((command|args):\s*)?", "", t)) for n, t in code]
        cmds = shell_commands(flat)
        joined = "\n".join(t for _, t in flat)
        src = "\n".join(t for _, t in code)
        seq = r"\s*(?:\[([^\]]*)\]|((?:\n\s*-\s+.*)+))"
        for m in re.finditer(rf"(?m)^\s*(?:-\s+)?command:{seq}(?:\s*\n\s*args:{seq})?", src):  # args continue the command
            items = []
            for flow, block in (m.group(1, 2), m.group(3, 4)):
                items += ["".join(x) for x in re.findall(r"\"((?:\\.|[^\"\\])*)\"|'([^']*)'|([^\s,]+)", flow or "")]
                items += [x.strip(" \"'") for x in re.findall(r"\n\s*-\s+(.*)", block or "")]
            at, end = (code[src.count("\n", 0, i)][0] for i in (m.start(), m.end()))
            if not any(at <= n <= end and shell_start(c) for n, c in cmds):
                cmds.append((at, argv(items)))
        for m in re.finditer(rf"""\[\s*["']?(?:[\w./-]*/)?({NAMES})["']?\s*,([^\]]*)\]""", joined):
            if list_start(m.group(1), [x.strip(" \"'\n") for x in m.group(2).split(",")]):
                cmds.append((flat[joined.count("\n", 0, m.start())][0], "claude -p " + m.group(0)))
    elif ext == ".py":
        return py_parts(text)
    elif ext in JS_EXT:
        return js_parts(text)
    elif ext in SHELL_EXT:
        cmds = shell_commands(numbered)
        code = [(i + 1, t) for i, t in logical(lines, 0, len(lines)) if not t.lstrip().startswith("#")]
    elif base in ("Makefile", "makefile", "GNUmakefile") or ext == ".mk":
        cmds = shell_commands([(n, re.sub(r"^\t[@+-]*", "", t)) for n, t in numbered if t.startswith("\t")])
    else:
        return [], []
    return [(n, c) for n, c in cmds if shell_start(c) or c.startswith("claude -p [")], code


def script_rows(path, text):
    starts, code = parts(path, text)
    if not starts:
        return []
    flat = [(n, re.sub(r"""["']\s*,\s*["']""", " ", t)) for n, t in code]  # ["gh", "pr", "diff"] reads as gh pr diff
    found = first(OTHERS, [(n, LIST_FLAG.sub("", re.sub(r"Bash\([^)]*\)", "", t))) for n, t in flat])
    if not found:
        return []
    publish = first(PUBLISH, [(n, re.sub(r"Bash\([^)]*\)", "", t)) for n, t in flat])
    rows, seen = [], set()
    for n, cmd in sorted(starts):
        if n in seen:
            continue
        seen.add(n)
        lists = [(m.group(1), re.sub(r"[\"'=]", " ", m.group(2))) for m in LIST_FLAG.finditer(cmd)]
        allow = [(f, v) for f, v in lists if not f.startswith("disallowed")]
        opened = next((o for o in (open_tool(ENTRY.findall(v)) for _, v in allow) if o), None)
        boxed = bool(READ_ONLY_BOX.search(cmd))
        closed = any(f == "tools" for f, _ in allow) and not opened  # --tools limits what exists, so approval flags add nothing
        flag = None if closed or boxed else flag_right(cmd)
        right = (flag[0], flag[1], n) if flag else (f"{opened[0]} in its tool list", opened[1], n) if opened else None
        if not right and not allow and not boxed and publish:
            right = (" ".join(publish[1].group(0).split()), "may push or publish", publish[0])
        r = row(path, n, "the agent started here", (source_of(found[1]), found[0]), right, bool(lists) or boxed)
        if r:
            rows.append(r)
    return rows


def is_doc(path):
    if AGENT_DIR.search(path):
        return True
    m = PLUGIN_DIR.match(path)
    return bool(m) and os.path.isdir(os.path.join(m.group(1) or ".", ".claude-plugin"))


def agent_scan(path, text):
    """Rows for a command or agent file, a schedule or a script; [] for every other file."""
    if path.endswith(".md"):
        return doc_rows(path, text.splitlines()) if is_doc(path) else []
    if not re.search(NAMES, text):
        return []
    return script_rows(path, text)


def read(path):
    """(text, None), or (None, why it was not checked)."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as e:
        return None, f"could not read: {e.strerror}"
    if len(data) > MAX_BYTES:
        return None, "larger than 1 MB"
    if data.startswith(b"bplist"):
        return None, "binary plist"
    return data.decode("utf-8-sig", "replace"), None


def candidate(path):
    """True for a path whose name can be one of the kinds above, so only such a file can be reported as not checked."""
    base = os.path.basename(path)
    if base == "pnpm-lock.yaml":  # large and can never hold an agent start
        return False
    ext = os.path.splitext(base)[1]
    if ext == ".md":
        return is_doc(path)
    return (ext in ("", ".yml", ".yaml", ".plist", ".service", ".py", ".mk", ".cron", ".crontab", *SHELL_EXT, *JS_EXT)
            or base == "package.json" or bool(CRONTAB.search(path)))


def check(path, relevant=False):
    """Rows for one path; with relevant=True, truthy when the path is worth scanning."""
    if path.endswith(".timer"):
        path = path[:-6] + ".service"
        if not os.path.exists(path):
            return []
    if not candidate(path):
        return []
    workflow = path.endswith((".yml", ".yaml"))
    text, why = read(path)
    if why:  # a file that cannot be read may be anything, so say it was not checked
        return [(path, 0, "not-checked", why)]
    if workflow and re.search(r"(?m)^jobs:\s*$", text):
        return [path] if relevant else scan(path, text)
    try:
        if relevant:
            return is_doc(path) if path.endswith(".md") else bool(re.search(NAMES, text) and parts(path, text)[0])
        return agent_scan(path, text)
    except Exception as e:  # untrusted input: a parser failure is a not-checked row, never silence
        return [(path, 0, "not-checked", f"could not parse: {type(e).__name__}")]


def main():
    relevant = "--relevant" in sys.argv[1:]
    seen = set()
    paths = [p.rstrip("\n") for p in sys.stdin if p.strip()]
    if not paths:
        print("nothing checked: no paths on stdin", file=sys.stderr)
        return 2
    matched = 0
    for path in paths:
        rows = check(path, relevant)
        unit = path[:-6] + ".service" if path.endswith(".timer") else path  # check() reads a timer's service
        matched += bool(rows) or candidate(unit if os.path.exists(unit) else path)
        if relevant:
            if rows:
                print(path, flush=True)
            continue
        for r in rows:
            if r not in seen:  # a timer and its service name the same file
                seen.add(r)
                print("\t".join(map(str, r)), flush=True)
    if not matched:
        print("not applicable: 0 of %d files" % len(paths), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
