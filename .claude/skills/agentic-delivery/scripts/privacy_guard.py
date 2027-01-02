#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=deny a GitHub write whose title or body matches the repo banlist except into a sibling repo of the origin owner and deny a write into Perun that names the session repository, review=2027-01-30
"""privacy_guard.py — PreToolUse(Bash) hook: DENY a GitHub write whose title or body matches the repo's banlist (a write into a sibling
repository of the session origin's owner is not scanned), and a write into the public Perun repository (SELF_REPO) that names the
repository of the session it is filed from.

WHY: the privacy gate scans the files a repo ships, and nothing scanned the text an agent publishes through `gh` or the API, so a
public issue body that named a private repository stayed up for weeks. This hook runs the repo's own banlist over the title and
body of each GitHub write before it is sent. A project's banlist does not list the project's own name (it is all over its files), so a
field report filed from that project's session into the public Perun repository carried the name past the banlist; the own-repository
rule below closes that.

Covers what comms_guard.py covers, through its extraction (imported, not copied): Bash `gh pr|issue|release create|edit|comment`,
and `curl` or `gh api` calls to repos/<owner>/<repo>/pulls or /issues. Title: `--title`/`-t`, `-f title=...`, JSON `title`. Body:
`--body`/`-b`/`--notes` (also with the quoted value attached, `-b"text"`), a heredoc, `$(cat FILE)`, `--body-file`/`-F FILE`, `-d`/`--input` JSON, `-f body=...`, `-F body=@FILE`. `-f`
text is scanned as typed (`@jane` is a mention); `-F` reads `@FILE`, and a file it cannot read is scanned as typed. Every write in a
command is read.

Also read here, not by comms_guard.py: `gh pr review --body`/`--body-file`; `gh pr merge --subject`/`-t` and `--body`/`--body-file` (the
squash text GitHub builds when neither is given is not read); each `gh` verb named here with `-R`/`--repo` ahead of it
(`gh issue -R o/r close`); `gh issue|pr close|reopen --comment`/`-c`; `gh label create|edit` (the new name, `--description`);
`curl` or `gh api` writes to repos/<owner>/<repo>/milestones or /labels (`title`, `name`, `new_name`, `description`); and
`git tag -m`/`--message`/`-F`/`--file` messages (no target repository, so always scanned). A body file the same command writes (`> F`,
`>> F`, `tee F`) is read from the heredoc that feeds it, not from the disk, which holds an old copy or none; what it writes any other way
(`echo`, `printf`, `cp`) is not read. Not covered: `gh repo edit`, `--fill`, PATCH of `issues/comments/ID`, POST of
`pulls/N/comments/M/replies`, `repos/<o>/<r>/releases`, labels attached through `issues/N/labels`, a tag name, a tag or close written inside
quotes (`bash -c "git tag ..."`; `"$(gh ...)"` is read), a `git` option other than
`-c`/`-C`/`--git-dir`/`--work-tree` whose value is a separate word (`git --namespace N tag`), `gh api graphql`,
`curl --data-urlencode` and `--json`; an API path whose repository is a command substitution or that follows more than 600 characters of
its call; a heredoc whose end word holds a space; a body fed to stdin by a pipe or `<` (`-F -`, `--body-file -`; a heredoc is read); text
that a shell variable or a command substitution other than `cat FILE` produces at run time; a single-quoted value with an escaped quote
inside, a `$'...'` string, an unquoted value attached to its option (`-btext`), a field or data option bundled with others in a `curl` or `gh api` call (`curl -sd '{...}'`); a relative body file after `cd DIR &&` or with `git -C DIR` (read from
the payload `cwd`, not DIR).

Patterns: the actionable lines (non-blank, first non-space character not `#`) of `.banlist.txt`, then `.banlist.local.txt`, at the git
top-level of the payload `cwd`; a linked worktree lacks the gitignored local file, so the main checkout's is read instead. Each line
is an ERE run through `grep -E` over each line of the text, as `scripts/ci-gates.sh privacy` does: case-sensitive, and an invalid ERE
is skipped here (the gate fails closed on it).

Scope: the banlist is the session repo's and runs over every write except one whose explicit target is another repository of the
session origin's owner (a sibling): a private repository's name belongs in a write into that repository. The session's own repository
(named or implicit), SELF_REPO, every other owner's repository and a session with no usable `origin` stay scanned: a private target
cannot be told from a public one without a network call, and a wrong deny is cheaper than a leak. Residuals: a public sibling in the
origin's organisation is not scanned, and another owner's private repository is, so a legitimate name in it is denied. The target is
`-R`/`--repo OWNER/REPO` (quoted, or with a `github.com/` host), a github.com URL, or a `repos/OWNER/REPO/(issues|pulls|milestones|labels)` path, read from
the write's own region only: from the write to the next gh or curl write or the end of its command line (`&&`, `||`, `;`, `|`, `&`,
a newline, a `#` comment), with each heredoc body, each quoted string that holds a space and a one-word title or body blanked first, so
text that only mentions a repository (a body quoting `-R acme/other`, a later `echo`) sets no target. A `.git` suffix is dropped. A
write that names several repositories is skipped only when every one is a sibling; a target set by `GH_REPO` is not seen.

Own-repository rule: a write that targets SELF_REPO (read as above) from a session whose `origin` remote names another repository is
denied when its title or a body line names that repository, as `owner/name` or as the bare name (case-insensitive, whole word; a short
plain name is skipped, see `_own_names`). No network: a missing `origin`, an unparsable URL or a session inside SELF_REPO has no such
rule, and a target set by `GH_REPO` is not seen.

Output: on a hit, exit 2 and a stderr reason that names each hit as `title` or `body line N`, a banlist hit adding the pattern's 1-based
number among the actionable lines above. The matched text and the repository's name are never printed. Otherwise exit 0 and print nothing.
FAIL OPEN: a non-Bash tool, no git repo, no banlist, no title or body, an unreadable body file (a readable title is still checked),
bad stdin, a missing `grep` or `git`, or any error allows. Register it WITHOUT `|| true`, which would turn the deny into an allow. Opt
out for a session or a project with `PERUN_PRIVACY_GUARD=off` (settings `env`; a `VAR=off` prefix on the command never reaches a hook).
Side effects: read-only `git rev-parse` and `git remote get-url`, `grep` and file reads; no network. Test: scripts/test_privacy_guard.py.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHOWN = 5  # hits named in the deny reason
SELF_REPO = "protocol/perun"  # lower case; same constant as contribution/scripts/prefile_check.sh
# A repository a write names: `-R`/`--repo OWNER/REPO` (quoted, or with a github.com host), a github.com URL, or a REST path `repos/OWNER/REPO/issues`.
TARGETS = re.compile(r"(?:(?<![\w-])(?-i:--repo[ =]+|-R[ =]*)[\"']?(?:github\.com/)?|https?://github\.com/|git@github\.com:)([\w.-]+)/([\w.-]+)"
                     r"|\brepos/([\w.-]+)/([\w.-]+)/(?:pulls|issues|milestones|labels)\b", re.I)
END = re.compile(r"&&|\|\||[;|]|(?<![<>&\\])&(?!>)|(?<!\\)\n|(?<=\s)(?<!\\[ \t])#")  # the end of a command line: a separator, a newline that is not escaped, a comment
# `gh` writes that comms_guard.GH does not match: `pr review|merge`, and `-R`/`--repo` before the verb.
REPO = r"(?:(?:-R|--repo)(?:[ \t]+|=|(?![\s=]))[^\s;&|]+\s+)*"
MORE_GH = re.compile(rf"\bgh\s+{REPO}(pr|issue|release)\s+{REPO}(create|edit|comment|review|merge)\b")  # searched like EXTRA
# A bundle of short options up to its last letter, which takes the text. The first class is every letter that takes no value in some
# `gh` write read here (`gh <command> --help`); ponytail: one set for all commands, one set per command if a wrong read ever denies.
BUNDLE = re.compile(r"(?<!\S)-[acdefmprsw]+(?=[bcdntF](?:[ \t=\x00]|$))")
# Writes comms_guard does not read (it lints prose; these only need the banlist). Group "kind" picks the reader in `_extra`.
# It searches the command as `outgoing` blanks it: a quoted option value is one word, and `;`, `|`, `&` or a newline ends the command.
EXTRA = re.compile(rf"\bgh\s+{REPO}(?:issue|pr)\s+{REPO}(?P<close>close|reopen)\b|\bgh\s+{REPO}label\s+{REPO}(?:(?P<label>create)|(?P<relabel>edit))\b"
                   r"|\bgit\s+(?:(?:-[Cc]|--git-dir|--work-tree)\s+\S+\s+|-(?![Cc]\s|-(?:git-dir|work-tree)\s)\S+\s+)*(?P<tag>tag)(?![\w-])"
                   r"|(?:\bcurl\b|\bgh\s+api\b)[^\n;|&]{0,600}?\brepos/(?:[^/\s'\"]+/[^/\s'\"]+|\$\{?\w+\}?)/(?P<rest>milestones|labels)(?![\w.-])")


def _git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", cwd or ".", *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):  # no git, or too slow: nothing to read, so the caller allows
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def patterns(cwd, strict=False):
    """The actionable banlist lines (the rule of ci-gates.sh collect_patterns), .banlist.txt then .banlist.local.txt; [] outside a repo.
    `strict`, for a caller that refuses what it cannot check, raises OSError when git gives no answer inside a repository or a list that
    is there cannot be read."""
    top = _git(cwd, "rev-parse", "--show-toplevel")
    common = top and _git(cwd, "rev-parse", "--git-common-dir")  # relative to `cwd` or absolute; git before 2.31 has no --path-format
    if strict and not common and any(os.path.exists(os.path.join(cwd, *[".."] * n, ".git")) for n in range(cwd.count(os.sep) + 1)):
        raise OSError("git gave no answer, so the privacy list was not read")
    if not top:
        return []
    local = os.path.join(top, ".banlist.local.txt")
    if common and not os.path.isfile(local):  # gitignored, so a linked worktree lacks it: use the main checkout's
        local = os.path.join(cwd or ".", os.path.dirname(common), ".banlist.local.txt")
    out = []
    for f in (os.path.join(top, ".banlist.txt"), local):
        try:
            with open(f, encoding="utf-8-sig", errors="replace") as fh:  # -sig: a byte order mark is not part of the first line
                out += [s for s in (ln.lstrip() for ln in fh.read().split("\n")) if s and not s.startswith("#")]
        except OSError as e:
            if strict and (os.path.islink(f) or not isinstance(e, FileNotFoundError)):  # a link to nothing is a list that cannot be read
                raise
    return out


def scan(text, pats):
    """[(line number, pattern number)] for each pattern that matches a line of `text`: one `grep -E` per pattern, as the privacy gate runs it."""
    if not text or not pats:
        return []
    data = text.encode("utf-8", "replace")

    def grep(*args):
        return subprocess.run(["grep", "-aE", *args], input=data, capture_output=True, timeout=10)

    if grep("-q", *[a for p in pats for a in ("-e", p)]).returncode == 1:  # 1: no pattern matches, so there is nothing to locate
        return []
    hits = []
    for i, p in enumerate(pats, 1):
        r = grep("-n", "-e", p)
        if r.returncode == 0:  # 1: no match; 2: an invalid ERE, skipped
            hits += [(int(n), i) for n in re.findall(rb"^(\d+):", r.stdout, re.M)]
    return hits


def _origin(cwd):
    """(owner, name), lower case, of the session's `origin` remote, or None when there is none, it is unparsable or it is SELF_REPO itself."""
    m = re.search(r"([^/:\s]+)/([^/:\s]+?)(?:\.git)?/?$", _git(cwd, "remote", "get-url", "origin"))
    return None if not m or "/".join(m.groups()).lower() == SELF_REPO else tuple(g.lower() for g in m.groups())


def _own_names(cwd, origin=None):
    """Regex for the names of the session's own repository, read from its `origin` remote (or given as `origin`), or None when there is
    no usable `origin` or the session is in SELF_REPO itself. Matches `owner/name`, and the bare name when it is distinctive;
    case-insensitive, whole word."""
    o = origin or _origin(cwd)
    if not o:
        return None
    # ponytail: the bare name counts only when distinctive (it holds - _ . or has 8+ characters). A short plain name (`app`, `api`) is an
    # ordinary word and would deny normal text, so it is caught only as owner/name. Upgrade: a list of the session's own words (org, package).
    names = ["/".join(o)] + ([o[1]] if re.search(r"[-_.]", o[1]) or len(o[1]) >= 8 else [])
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, names))})(?!\w)", re.I)


def _sibling(target, origin):
    """True when `target` ("owner/name") is another repository of the origin's owner; SELF_REPO never is."""
    return target.split("/")[0] == origin[0] and target not in ("/".join(origin), SELF_REPO)


def _try(fn, *args):
    try:
        v = fn(*args)
    except (OSError, ValueError, AttributeError):  # unreadable file, non-JSON data
        return ""
    return v if isinstance(v, str) else ""


def _targets(G, tail, after, end, texts):
    """The `owner/name` (lower case) of each repository a write names in its own region: `tail` (the command text from the write on)
    up to offset `end`, the next write, or to the end of its command line found after offset `after`, the end of the write's own match.
    A heredoc body, a quoted string that holds a space and a one-word title or body are blanked first: text only mentions a repository."""
    plain = G._plain(tail, lambda s: not re.search(r"\s", s))  # a quoted `-R "o/r"` or URL has no space and stays
    cut = END.search(plain, after)
    plain = plain[:max(after, min(end, cut.start() if cut else end))]
    for t in texts:
        if t and len(t) < 400 and len(t.split()) == 1:  # whole word only: a title `t` must not eat the `t` of `protocol/perun`
            plain = re.sub(rf"(?<![^\s\"'=]){re.escape(t)}(?![^\s\"'])", " ", plain)
    return [re.sub(r"\.git$", "", f"{a or c}/{b or d}".lower()) for a, b, c, d in TARGETS.findall(plain)]  # a clone URL ends in .git


def _unbundle(G, own):
    """`own`, the command text of one `gh` write, with a text option bundled after options that take no value (`-sb`, `-dt`) written
    apart (` -b`, ` -t`) at the same length, so offsets line up. A quoted string, a comment and a heredoc body stay as they are."""
    out = list(own)
    for m in BUNDLE.finditer(G._plain(own)):
        out[m.start():m.end()] = " " * (len(m.group()) - 1) + "-"
    return "".join(out)


def _extra(G, kind, tail, cwd):
    """(title, body) of one EXTRA write, `tail` being its own command line; "" for a part that is absent or unreadable."""
    def flags(names):
        return [_try(G._value, r, cwd) for r in G._flags(tail, names)]

    def files(names):
        return [_try(lambda r=r: G._file(G._value(r, cwd) or "", cwd, tail)) for r in G._flags(tail, names)]

    title, body = [], []
    if kind == "close":
        body = flags(r"--comment|-c")
    elif kind == "tag":
        body = flags(r"--message|-[asf]*m") + files(r"--file|-[asf]*F")
    elif kind == "rest":
        for key, into in (("title", title), ("name", title), ("new_name", title), ("description", body)):
            into.append(_try(G._rest_field, tail, cwd, key, True))
    else:  # label: the new name is `--name`, or the word after `create` that no flag takes (after `edit` that word is the old name)
        body = flags(r"--description|-d")
        title = flags(r"--name|-n")
        try:
            import shlex  # only a label write needs it; every other command skips the import
            words = shlex.split(tail, comments=True)
            words = iter(words[words.index("create") + 1:] if kind == "label" else ())
        except ValueError:  # an unbalanced quote: no name to read
            words = iter(())
        for w in words:
            if w in ("-R", "--repo", "-c", "--color", "-d", "--description", "-n", "--name"):
                next(words, None)
            elif not w.startswith("-"):
                title.append(w)
    return "\n".join(filter(None, title)), "\n".join(filter(None, body))


def outgoing(cmd, cwd):
    """[(targets, title, body)] for each covered GitHub write in `cmd`, `targets` being the repositories it names (see `_targets`); ""
    stands for a part that is absent or unreadable, and [] for no write. A body file the command writes itself reads as the heredoc that
    feeds it."""
    sys.path.insert(0, HERE)
    import comms_guard as G
    disk, out = G._read, []
    line = cmd.replace("\\\n", "  ")  # a line that ends in `\` goes on; the same length, so offsets line up

    def read(path, cwd):  # the command writes this file itself: the disk holds an old copy or none, so read the heredoc that feeds it
        lines = {line.rfind("\n", 0, w.start()) for w in re.finditer(rf"(?:>>?|\btee\s+(?:-\S+\s+)*)\s*[\"']?{re.escape(path)}[\"']?(?=[\s;&|)]|$)", cmd)}
        if not lines:
            return disk(path, cwd)
        return "\n".join(h.group(3) for h in G._heredocs(cmd) if line.rfind("\n", 0, h.start()) in lines)  # the heredoc opens on the line of the redirect: `cat > F <<'EOF'`

    G._read = read  # ponytail: patched around the extraction so it stays imported, not copied (one hook process, one command)
    try:
        plain = G._plain(cmd)
        # An EXTRA write only mentioned in a quoted string, a comment or a heredoc body is not one, so these are blanked too, except a quoted
        # path and `"$(gh ...)"`.
        words = G._plain(cmd, lambda s: "repos/" in s and not re.search(r"\s", s) or re.match(r"\"\$\(\s*(?:gh|curl|git)\b", s))
        writes = sorted([*G.GH.finditer(line), *G.REST.finditer(line), *EXTRA.finditer(words),
                         *(m for m in MORE_GH.finditer(words) if not G.GH.match(line, m.start()))], key=lambda m: m.start())
        for i, m in enumerate(writes):
            tail = cmd[m.start():]
            end = writes[i + 1].start() - m.start() if i + 1 < len(writes) else len(tail)
            cut = END.search(plain, m.end())
            stop = cut.start() if cut else len(cmd)
            start = max((m.start() + x.start() for x in re.finditer(r"\bcurl\b|\bgh\s+api\b", plain[m.start():m.end()])), default=m.start())  # G.REST can begin at an earlier call
            h = next(G._heredocs(cmd, start), None)
            own = cmd[start:stop] + (cmd[h.start(3) - 1:h.end()] if h and h.start() < stop < h.end() else "")  # its command line and the heredoc opened on it
            # Read as typed and split: `-mweb` is a value (milestone "web"), and split it would hide the text after it. `git tag` has its own reader.
            owns = (own,) if m.lastgroup == "tag" or m.re is G.REST else tuple(dict.fromkeys((own, _unbundle(G, own))))
            if m.re is EXTRA:
                texts = [_extra(G, m.lastgroup, t, cwd) for t in owns]
            elif m.re is G.GH or m.re is MORE_GH:  # `own` first: in `tail` the `--body` of a later command hides this one's `--body-file`
                titles = r"--title|-t" if m.re is G.GH else r"--title|--subject|-t"  # only a merge has a --subject: in `tail` it belongs to a later command
                texts = [(_try(lambda: next((G._value(r, cwd) for r in G._flags(t, titles)), None)), _try(G._gh_body, t, m.group(1), cwd))
                         for t in ((*owns, tail) if m.re is G.GH else owns)]  # a later `git checkout -b X` is not a merge body
            else:
                texts = [(_try(G._rest_field, t, cwd, "title", True), _try(G._rest_field, t, cwd, "body", True)) for t in (own, tail)]
            title, body = ("\n".join(dict.fromkeys(filter(None, part))) for part in zip(*texts))
            out.append(([] if m.lastgroup == "tag" else _targets(G, tail, m.end() - m.start(), end, (title, body)), title, body))
    finally:
        G._read = disk
    return out


def _named(hits):
    """The first SHOWN hits joined by `; `, then how many more there are."""
    return "; ".join(hits[:SHOWN]) + (f"; {len(hits) - SHOWN} more" if len(hits) > SHOWN else "")


def verdict(cmd, cwd):
    """(exit code, stderr text) for one Bash command: 2 and a reason without the matched text or the session repo's name when a title or
    body line matches the banlist (a write to a sibling repository of the origin's owner is not scanned) or, in a write to SELF_REPO,
    names the session's own repository."""
    if not re.search(r"\b(?:gh|curl|tag)\b", cmd):
        return 0, ""
    writes = [w for w in outgoing(cmd, cwd) if w[1] or w[2]]
    if not writes:
        return 0, ""
    pats = patterns(cwd)
    origin = _origin(cwd) if any(w[0] for w in writes) else None  # no usable origin: every write is scanned and there is no own-repository rule
    names = _own_names(cwd, origin) if origin else None
    ban, own = [], []
    for targets, title, body in writes:
        if not (origin and targets and all(_sibling(t, origin) for t in targets)):
            ban += [("title", i) for _, i in scan(title, pats)] + [(f"body line {n}", i) for n, i in scan(body, pats)]
        if names and SELF_REPO in targets:
            own += (["title"] if names.search(title) else []) + [f"body line {n}" for n, ln in enumerate(body.split("\n"), 1) if names.search(ln)]
    msg = []
    if ban:
        msg.append("Blocked: the title or body of this GitHub write matches the repo banlist (matched text withheld): "
                   f"{_named([f'{where} (pattern {i})' for where, i in dict.fromkeys(ban)])}. Remove or reword that text and send it again. "
                   "Patterns are numbered over the actionable lines of .banlist.txt, then .banlist.local.txt.")
    if own:
        msg.append(f"Blocked: this write to {SELF_REPO} names the session's own repository (name withheld): {_named(list(dict.fromkeys(own)))}. "
                   "Reword that text without the repository's name and send it again.")
    return (2, " ".join(msg)) if msg else (0, "")


def main():
    if os.environ.get("PERUN_PRIVACY_GUARD", "").lower() in ("off", "0", "false"):
        return 0
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            return 0
        code, msg = verdict(str((data.get("tool_input") or {}).get("command") or ""), str(data.get("cwd") or ""))
    except Exception:  # fail open: a broken privacy hook must never block work
        return 0
    if msg:
        if code != 2:  # a deny is recorded once, at the exit below
            try:  # record that the rail fired; this never changes the verdict
                import rail_log
                rail_log.fired("privacy_guard", "said")
            except Exception:
                pass
        print(msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    rc = main()
    if rc == 2:
        try:  # record that the rail fired; this never changes the verdict
            import rail_log
            rail_log.fired("privacy_guard")
        except Exception:
            pass
    sys.exit(rc)
