#!/usr/bin/env python3
# rail: owner=idea-critic, why=a council round is set up and closed the same way every time, review=2027-01-30
"""Set up and close a council round; references/in-session.md is the only source of the page's texts.

    council_round.py new <name> [--code] [--root DIR]   |   council_round.py close <folder>

Strict on purpose: PASS_TO_USER, REVISE or HOLD in capitals counts wherever it stands ("no reason to HOLD" is a HOLD),
so no verdict is lost; "not PASS_TO_USER" stops the close. Quoted lines, fenced code and lines copied from the brief don't count.
`close` also warns, without changing the exit code, when point 7 (stop rule) names no command in backticks (or script file)
and does not start with "none".
Exit 0 = done, 1 = the round is not complete, 2 = bad input or page. Nothing is written unless it is 0.
"""
import argparse
import datetime
import re
import subprocess
import sys
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "references" / "in-session.md"
ROLES = ("council", "failure", "not-undoable", "hidden-cost", "reader")
RESULTS = ("council", "twin-failure", "twin-not-undoable", "twin-hidden-cost")
RANK = {"PASS_TO_USER": 0, "REVISE": 1, "HOLD": 2}
WORD = re.compile(r"(?<![A-Za-z0-9])(PASS_TO_USER|REVISE|HOLD)(?![A-Za-z0-9])")
ADDED = "Use PASS_TO_USER, REVISE and HOLD in capitals only for final verdicts, each after a colon: the strictest one in your file counts. Put `> ` before a verdict you take back."
CLEAN = re.compile(r"(?i)(?:^|[:|]|\s[-–—=]\s)\W*(?:(?:verdict|action|(?=\w*\d)\w+)\W+)*$")  # all that may stand before a PASS_TO_USER
SMALL = re.compile(r"(?i)^(\W*(?:verdict|action)\b[^:|]{0,200}(?:[:|]|\s[-–—]\s)\W*)(revise|hold)\b")  # "Action 2: Hold" counts too


def stop(message, code=2):
    """Print the reason and exit."""
    print(f"council_round: {message}", file=sys.stderr)
    sys.exit(code)


def found(pattern, text, what):
    """The match in the page, or exit 2 naming what is missing."""
    if not (m := re.search(pattern, text, re.M | re.S)):
        stop(f"{PAGE.name} lacks: {what}")
    return m


def texts(folder, code):
    """File name -> content of the packet and the briefs, all cut from the page."""
    if not PAGE.is_file():
        stop(f"cannot read {PAGE}")
    page = PAGE.read_text(encoding="utf-8")

    def section(n):
        return found(rf"^## {n}\. [^\n]*\n(.*?)(?=^## |\Z)", page, f"section {n}")[1].strip()

    points = re.findall(r"^(\d)\. \*\*(.+?)\*\*[:,.]? *(.+)$", section(2), re.M)
    if [p[0] for p in points] != list("1234567"):
        stop(f"{PAGE.name} lacks: the seven points of section 2")
    files = {"packet.md": "# <the question>\n\n" + "".join(f"## {n}. {title}\n<!-- {text} -->\n\n" for n, title, text in points)}
    block = found(r"^## Brief to paste\s+```text\n(.*?)^```", page, "the block 'Brief to paste'")[1]
    slots = (r"<the council [^>]*>", r"<packet[^>]*>", r"<result file>", r"<separate copy>", r"<\d+; [^>]*>")
    role_slot, packet_slot, result_slot, copy_slot, calls_slot = (found(s, block, f"'{s}' in the brief")[0] for s in slots)
    names = role_slot[1:-1].split(" | ")
    if len(names) != len(ROLES):
        stop(f"{PAGE.name} lacks: five roles in the brief")
    calls = re.findall(r"\d+", calls_slot)[1 if code else 0]
    for role, name, result in zip(ROLES, names, RESULTS + ("reader",)):
        if role in ("council", "reader"):
            own = section(3 if role == "council" else 7)
        else:
            label = name.split(": ")[-1].capitalize()
            own = found(rf"^- \*\*{re.escape(label)}:\*\*[^\n]*", section(4), f"the twin '{label}' in section 4")[0]
            if code:
                own += "\n\n" + found(r"^Own code:[^\n]*", section(4), "'Own code:' in section 4")[0]
        brief = block.replace(role_slot, name)
        brief = brief.replace(packet_slot, str(folder / "packet.md") + ("; " + packet_slot[1:-1].split("; ", 1)[-1] if role == "reader" else ""))
        brief = brief.replace(result_slot, str(folder / f"{result}.md")).replace(calls_slot, calls)
        brief = (brief.replace(copy_slot, str(folder / f"copy-{role}")) if code
                 else re.sub(r" and,[^:\n]*" + re.escape(copy_slot), "", brief))
        files[f"brief-{role}.md"] = f"{brief}\n{own}\n" + ("" if role == "reader" else f"\n{ADDED}\n")
    return files


def ignored(folder):
    """Make a folder whose files stay out of git, whatever `.perun/.gitignore` says."""
    folder.mkdir(parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists() and not ignore.is_symlink():
        ignore.write_text("*\n", encoding="utf-8")


def new(name, code, root):
    """Write a round folder, all or nothing, and print one line per helper."""
    if not re.fullmatch(r"[A-Za-z0-9-]{1,60}", name):
        stop("name: letters, digits and hyphens, at most 60")
    if not root:
        git = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        root = git.stdout.strip() if git.returncode == 0 else "."
    perun = Path(root).resolve() / ".perun"
    folder = perun / "rounds" / f"{datetime.date.today():%Y%m%d}-{name}"
    if perun.is_symlink() or folder.parent.is_symlink() or folder.is_symlink() or folder.exists():
        stop(f"already exists, or a symlink in its path: {folder}")
    files = texts(folder, code)
    ignored(perun)
    ignored(folder.parent)
    folder.mkdir()
    for file, content in files.items():
        (folder / file).write_text(content, encoding="utf-8")
    for role in ROLES:
        print(f"Read {folder / f'brief-{role}.md'} and do what it says.")
    print("In this order: council, its repairs into the packet, the three twins, the work, the reader.", file=sys.stderr)


def lines(path):
    """(line, is code) for every line of a file; a fenced block that never closes stops the close."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        stop(f"missing: {path.name}", 1)
    fence = ""
    for line in text.splitlines():
        m = re.match(r"\s*(?:(?:[-+*]|\d+[.)])\s+)?(`{3,}(?!.*`)|~{3,})(.*)", line)
        yield line, bool(fence or m)
        if not fence:
            fence = m[1] if m else ""
        elif m and m[1].startswith(fence) and not m[2].strip():
            fence = ""
    if fence:
        stop(f"a code block never closes: {path.name}", 1)


def verdicts(path, copied):
    """[(verdict, reason)], one per line that counts: its strictest word, the rest of the line, [the words before it]."""
    out = []
    for line, code in lines(path):
        if code or line.lstrip().startswith(">") or line.strip() in copied:
            if WORD.search(line) and line.strip() not in copied:
                print(f"not counted (quote or code) in {path.name}: {line.strip()}", file=sys.stderr)
            continue
        line = SMALL.sub(lambda m: m[1] + m[2].upper(), line)
        if hits := list(WORD.finditer(line)):
            m = max(hits, key=lambda h: RANK[h[1]])
            if m[1] == "PASS_TO_USER" and not CLEAN.search(line[:m.start()]):
                stop(f"unclear in {path.name}, put the verdict after a colon: {line.strip()}", 1)
            rest = " ".join(line[m.end():].replace("|", " ").split())
            before = " ".join(re.sub(r"(?i)\bverdict\b|[*_`|#]", " ", line[:m.start()]).split()).strip(" :-–—")
            out.append((m[1], (rest.lstrip(".").strip(" *_`:,;—-") or "no reason given") + f" [{before}]" * bool(before)))
    return out


def packet(path):
    """(title, {point number: text}) with the page's comments left out."""
    title, points, number = "", {}, None
    for line, code in lines(path):
        heading = None if code else re.match(r"## ([1-7])\. ", line)
        if heading:
            number = int(heading[1])
            points[number] = ""
        elif number:
            points[number] += line + "\n"
        elif not title and line.startswith("# "):
            title = line[2:].strip()
    points = {n: " ".join(re.sub(r"(?s)<!--.*?-->", "", body).split()) for n, body in points.items()}
    empty = [str(n) for n in range(1, 8) if not points.get(n)]
    if empty or title in ("", "<the question>"):
        stop("packet.md: empty " + (f"point {', '.join(empty)}" if empty else "title"), 1)
    return title, points


def move_aside(record):
    """Rename an existing record before it is written again: a person may have added outcomes and later faults."""
    if record.exists():
        kept = record.replace(record.with_suffix(f".{record.stat().st_mtime_ns}.old"))
        print(f"the earlier record is kept: {kept}", file=sys.stderr)


def keep_copy(root, record, text):
    """In a linked worktree, write the record into the main checkout too: `git worktree remove` deletes ignored files.

    The copy goes to decisions/kept/, which the decision gate does not read. A failure only warns.
    """
    git = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-dir", "--git-common-dir"],  # no --path-format: git 2.31+
                         capture_output=True, text=True)
    dirs = [(Path(root) / d).resolve() for d in git.stdout.splitlines()]
    if git.returncode or len(dirs) != 2 or dirs[0] == dirs[1]:
        return
    perun = dirs[1].parent / ".perun"
    copy = perun / "decisions" / "kept" / record.name
    try:
        if dirs[1].name != ".git" or any(p.is_symlink() for p in (perun, copy.parent.parent, copy.parent, copy)):
            raise OSError("no main checkout, or a symlink in the path")
        ignored(copy.parent)
        move_aside(copy)
        copy.write_text(text, encoding="utf-8")
        print(f"copy kept in the main checkout: {copy}", file=sys.stderr)
    except OSError as e:
        print(f"not copied to the main checkout ({e}): `git worktree remove` deletes {record}", file=sys.stderr)


def close(folder):
    """Write the decision record of a complete round and print its two verdict lines."""
    folder = Path(folder).absolute()
    perun = folder.parent.parent
    record = perun / "decisions" / f"{folder.name}.md"
    if folder.parent.name != "rounds" or perun.name != ".perun" or not folder.is_dir():
        stop(f"not a round folder: {folder}")
    if any(p.is_symlink() for p in (perun, folder.parent, folder, record.parent, record)):
        stop("a symlink in the path of the round or its record")
    title, points = packet(folder / "packet.md")
    if not re.search(r"`[^`]+`|\S\.(py|sh)\b", points[7]) and not re.match(r"(?i)\W*none\b", points[7]):  # a warning only
        print("council_round: packet.md point 7 (stop rule) names no command in backticks that reads its signal (or write \"none\")", file=sys.stderr)
    seats, strictest = [], {}
    for seat in RESULTS:
        brief = folder / f"brief-{seat.split('twin-')[-1]}.md"
        got = verdicts(folder / f"{seat}.md", brief.read_text(encoding="utf-8").splitlines() if brief.is_file() else [])
        if not got:
            stop(f"no verdict in {seat}.md: {', '.join(RANK)} count, in capitals", 1)
        seats += [(seat, v, why) for v, why in got]
        strictest[seat] = max(got, key=lambda x: RANK[x[0]])
    if (folder / "packet.md").stat().st_mtime > max((folder / f"{seat}.md").stat().st_mtime for seat in RESULTS):
        stop("packet.md changed after every verdict: let the finder or a fresh twin check it", 1)
    twin = max(RESULTS[1:], key=lambda s: RANK[strictest[s][0]])
    two = [f"council: {' '.join(strictest['council'])}", f"evil_twin: {strictest[twin][0]} {twin}: {strictest[twin][1]}"]
    findings = [f"- {seat}: {v} {why}" for seat, v, why in seats if v != "PASS_TO_USER"]
    dates = [f"{p} {datetime.datetime.fromtimestamp((folder / f'{p}.md').stat().st_mtime):%Y-%m-%d %H:%M}" for p in ("packet", *RESULTS)]
    if other := sorted(p.name for p in folder.glob("*.md") if p.stem not in ("packet", *RESULTS) and not p.name.startswith("brief-")):
        print(f"not read: {', '.join(other)}", file=sys.stderr)
    ignored(record.parent)
    move_aside(record)
    text = [f"question: {title}", f"version: {points[3]}", *two, "", *findings, "", f"last changed: {', '.join(dates)}", f"folder: {folder}", ""]
    record.write_text("\n".join(text), encoding="utf-8")
    keep_copy(perun.parent, record, "\n".join(text))
    print("\n".join(two))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=(
        "new --root DIR: where .perun/ goes (default: the top of the repository). In a session started in a subfolder "
        "give that folder: without it the round lands at the top, and that folder's decision gate does not find the record. "
        "close in a linked worktree also copies the record to the main checkout, .perun/decisions/kept/."))
    sub = parser.add_subparsers(dest="command", required=True)
    n = sub.add_parser("new")
    n.add_argument("name")
    n.add_argument("--code", action="store_true", help="the helpers run your own code in a separate copy")
    n.add_argument("--root")
    sub.add_parser("close").add_argument("folder")
    a = parser.parse_args()
    new(a.name, a.code, a.root) if a.command == "new" else close(a.folder)
