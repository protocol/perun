#!/usr/bin/env python3
"""review_checks.sh at a terminal prints the summary, the worst ten findings and the path of the JSON; a pipe gets the JSON as before."""
import json
import os
import pathlib
import pty
import re
import subprocess
import tempfile

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/review_checks.sh"


def terminal_run(cmd, cwd, env):
    """Run cmd with a pseudo terminal as stdin, stdout and stderr; return (screen text, exit code)."""
    main, side = pty.openpty()
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=side, stdout=side, stderr=side)
    os.close(side)
    seen = b""
    while True:
        try:
            part = os.read(main, 4096)
        except OSError:  # Linux: EIO once the other side is closed
            break
        if not part:
            break
        seen += part
    os.close(main)
    return seen.decode().replace("\r", ""), proc.wait()


with tempfile.TemporaryDirectory() as tmp:
    repo = pathlib.Path(tmp, "acme")
    repo.mkdir()
    env = dict(os.environ, TMPDIR=tmp, GIT_CONFIG_GLOBAL=os.devnull)
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
    subprocess.run(["git", *who, "commit", "-qm", "empty", "--allow-empty"], cwd=repo, env=env, check=True)
    for name in range(12):
        (repo / f"f{name:02}.py").write_text("x = 1  # \u202e\n", encoding="utf-8")
    for args in (["add", "."], [*who, "commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=repo, env=env, check=True)
    cmd = ["bash", str(SCRIPT), "--base", "HEAD~1", "--only", "invisible-chars"]

    piped = subprocess.run(cmd, cwd=repo, env=env, capture_output=True, text=True, check=True)
    rows = json.loads(piped.stdout)  # control: a pipe gets the JSON alone, the messages stay on stderr
    found = [r for r in rows if r["rule"] != "not-checked"]
    assert len(found) == 12 and "review_checks: NOT RUN:" in piped.stderr, piped
    assert "Exit code 0" not in piped.stdout + piped.stderr, piped

    try:
        probe = pty.openpty()
    except OSError as e:  # some command sandboxes hand out no pseudo terminal; CI always has one
        if os.environ.get("CI"):
            raise
        print(f"ok: a pipe is unchanged; SKIPPED the terminal part (no pseudo terminal here: {e})")
        raise SystemExit(0)
    for end in probe:
        os.close(end)
    screen, code = terminal_run(cmd, repo, env)
    lines = screen.splitlines()
    assert code == 0 and '"tool"' not in screen, screen

    def at(start):
        return next((i for i, line in enumerate(lines) if line.startswith(start)), None)

    order = [at(s) for s in ("Review checks of ", "Exit code 0 means the checks ran", "Worst 10 of 12 findings", "All ")]
    assert None not in order and order == sorted(order) and order[0] <= 2 and order[-1] == len(lines) - 1, screen
    assert "12 findings: " in lines[order[0]], screen
    worst = lines[order[2] + 1:order[3]]
    assert len(worst) == 10 and all(re.search(r" f\d\d\.py:1  invisible-chars/", line) for line in worst), screen
    path = re.search(r"\(JSON\): (\S+)", lines[-1]).group(1)
    assert json.loads(pathlib.Path(path).read_text()) == rows, path
print("ok: terminal shows summary, worst ten, JSON path; a pipe is unchanged")
