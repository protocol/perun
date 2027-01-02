#!/usr/bin/env python3
"""A check that measured nothing must not read as a pass.

Runs every script listed in the skills' INDEX*.md files that judges a repository, folder or file, twice: in an empty folder, and in a folder
that is no git repository and holds one file no check reads. Exit 0 is accepted only when the output says nothing was checked. A listed script
must be in RUN or NO_VERDICT, so a new one cannot skip this test. A usage error fails: it never reached the check. Also checks where `.git`
counts, the wording when a relevant file was there, and that comms_lint.py takes --kind comment. No network: gh is faked.
"""
import glob
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(ROOT, ".claude", "skills")
SAYS_NOTHING = re.compile(
    r"nothing checked|not applicable: 0 of|nothing compared|nothing to price|COULD_NOT_CHECK|scanned 0 files|no HTTP handler|"
    r": no (source files?|source file found|migration files|SQL files|supported web app|credential check|gate stages)")
USAGE = re.compile(r"(?im)^\s*usage:(?!\s*git )|unrecognized arguments|arguments? (is|are) required|unknown option|expected (one|at least one) argument|need exactly one")

# script -> its arguments inside the folder. `input.json` never exists, `{empty}` is a file holding `{}` outside the folder; a `< ` prefix
# means the script reads paths on stdin.
RUN = {name: args for args, names in {
    ".": "attempt_limit_map ci_cost_advisor ci_cost_lint committed_personal_data context_audit cost_limit_map csrf_cookie_map derived_numbers "
         "design_drift gate_map header_config http_timeout_map insecure_defaults invisible_chars lint_ui_slop migration_lock_map "
         "ownership_sibling_check pii_data_map reaper_lint redos_map route_auth_map sandbox_probe source_scan_tests sql_policy_map tenant_scope_check "
         "vendor_drift binaries_gate",
    "--root .": "clock_lint env_lint dependency_currency measure_preflight pipeline_hub",
    "--repo . --base HEAD": "context_pack impact_map sibling_sweep union_overlap",
    "--base HEAD": "partition_diff review_checks.sh",
    "--base HEAD --head HEAD": "fix_class_gate refix_gate",
    "--base HEAD --head HEAD --allow 1": "closes_lint",
    "--base HEAD --source input.json": "doc_figures",
    "--since HEAD": "review_digest",
    "HEAD": "conflict_graph",
    "HEAD HEAD": "flake_holder freeze_gate moved_code",
    "HEAD HEAD --root .": "wired_check",
    "input.json": "finding_ground_check finding_verdict findings_register_check merge_findings outline prevention_lint "
                  "readout_check roadmap_rank security_verify",
    "input.json .": "secret_exposure_triage",
    "input.json input.json": "score_review shot_diff",
    "{empty}": "coverage_ledger rate_window_check",
    "{empty} {empty}": "prefile_check.sh",
    "{empty} --root .": "report_contract_lint",
    "--repo . --transcript {empty}": "read_coverage",
    "--head HEAD": "identity_gate",
    "--file input.json": "status_update_lint status_vocab_lint validate_verdict validate_status_claims",
    "--kind message --file input.json": "comms_lint",
    "--checks input.json --id x --file input.json": "reader_check",
    "--design input.json --app input.json": "parity_differ token_differ",
    "--dir . --baseline input.json": "token_ratchet",
    "--session input.json": "token_report",
    "--changed input.json": "vacuous_test_gate",
    "--local .": "org_leak_sweep",
    "": "bizops_check discovery_check mutation_changed operating_selfcheck output_safety_check positioning_check teardown_lint "
        "supply_chain_check.sh",
    "< ": "agent_workflow_injection mcp_config_check pipefail_sigpipe line_leads",
    "< --base HEAD": "dep_risk",
}.items() for name in (n if "." in n else n + ".py" for n in names.split())}

NO_VERDICT = {
    "shell library, sourced by other scripts": "_clean_union.sh _dirty_guard.sh _lock.sh _wt_probe.sh",
    "hook: judges one tool call or session event": "audit_report_gate bypass_guard ceo_altitude_guard comms_guard context_nudge "
        "cost_statusline decision_gate destructive_guard destructive_guard_core finding_guard freeze_hook handback_cap handoff_inject "
        "lane_cap lane_cwd_guard lane_resume_nudge outcome_claim_guard perun_auto_update pipe_mask_guard plan_gate privacy_guard "
        "repeat_poll_guard reply_cap session_brief stall_guard stamp_guard stop_reminder subagent_brief_lint subagent_start_inject "
        "terse_reply_check zsh_refused_note",
    "reads or writes GitHub, an issue board or a tracker": "audit_sweep board_common board_post board_state board_sync claim_check "
        "claim_probe file_finding flow_alarm gh_rest issue_gate land_pr land_ready land_train.sh landing_watchdog merge_train "
        "org_audit_driver org_inventory org_settings_audit partial_pass post_review.sh pr_asks pr_findings pr_state premise_check "
        "repo_settings_audit review_gate review_status surface_check tracker_check tracker_weekly_update train_land.sh post_deploy_check "
        "share_learning",
    "shared library, imported by other scripts": "file_count.py row_grade.py shell_text.py",
    "runs, admits or records work; no verdict on the folder": "admission_check baseline_guard bg_admit branch_notrack check_runner value_line "
        "clean_finished.sh escaped_defects feedback_ledger feeder_order fitness_tick flake_ledger focus_gate focus_kit gate_cache "
        "handback heavy_gate host_accept host_installer host_probe host_safety job_lease lane_guard lane_liveness lane_patch "
        "lane_worktree.sh like_for_like lkg merge_checkpoint.sh peer_ack perf_compare.sh perun_policy pipeline_profile preflight "
        "pregate_parity priority_gate queue_guard reap_own.sh reclaim_disk.sh red_main restore_ledger review_feedback run_budget "
        "run_ledger.sh scope_creep_check scrub_env.sh serial_gate stage_run train_flake.sh train_yield",
    "report, list, classifier or advice; no pass or fail": "dep_scope dynamic_probe learning_to_pr provision_tools.sh "
        "rail_log sandbox_preflight spend_hub spend_report task_ledger tier_gate exploit_rank weekly_receipt "
        "lead_summary",
    "model call or compose step, not a judge of a folder": "app_pentest.sh compose_check council council_round veche",
}
def listed():
    """{script name: path} for every script row in the skills' INDEX*.md files."""
    out = {}
    for index in glob.glob(os.path.join(SKILLS, "*", "INDEX*.md")):
        with open(index, encoding="utf-8") as fh:
            for name in re.findall(r"(?m)^\| `scripts/([^`/]+\.(?:py|sh))`", fh.read()):
                out[name] = os.path.join(os.path.dirname(index), "scripts", name)
    return out


def run(path, args, holds_file):
    """(exit code, output) of one script started in a fresh folder outside any repository."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        folder, bin_dir = os.path.join(tmp, "folder"), os.path.join(tmp, "bin")
        os.mkdir(folder)
        os.mkdir(bin_dir)
        with open(os.path.join(bin_dir, "gh"), "w") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(bin_dir, "gh"), 0o755)
        if holds_file:
            with open(os.path.join(folder, "photo.png"), "wb") as fh:
                fh.write(b"\x89PNG\r\n\x1a\n\0\0")
        stdin = "photo.png\n" if holds_file and args.startswith("< ") else ""
        env = {"PATH": os.pathsep.join([bin_dir, os.environ.get("PATH", "/usr/bin:/bin")]), "HOME": tmp, "TMPDIR": tmp,
               "GIT_CEILING_DIRECTORIES": tmp, "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
        empty = os.path.join(tmp, "empty.json")
        with open(empty, "w") as fh:
            fh.write("{}\n")
        cmd = ["bash" if path.endswith(".sh") else sys.executable, path, *args.removeprefix("< ").replace("{empty}", empty).split()]
        p = subprocess.run(cmd, cwd=folder, env=env, input=stdin, capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout + p.stderr


def silent_pass(item):
    """(name, problem) rows for the runs that ended 0 without saying nothing was checked, or never got past the arguments."""
    name, path = item
    bad = []
    for holds_file, where in ((False, "empty folder"), (True, "folder without git")):
        code, output = run(path, RUN[name], holds_file)
        if code == 0 and not SAYS_NOTHING.search(output):
            bad.append((name, f"{where}: exit 0, output {output.strip()[:120]!r}"))
        elif USAGE.search(output) and not SAYS_NOTHING.search(output):
            bad.append((name, f"{where}: usage error, output {output.strip()[:120]!r}"))
    return bad


def cases(scripts):
    """(label, ok) rows for the single cases: where `.git` counts, what the message says when a relevant file was there."""
    def go(name, args, files, stdin="", cwd_git=False, below=".git"):
        """Run one script in a fresh folder holding `files`, stored below a `{below}/` folder; `{root}` in args is that folder."""
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(os.path.realpath(tmp), below, "work")
            os.makedirs(root)
            for rel, text in files.items():
                os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
                with open(os.path.join(root, rel), "w") as fh:
                    fh.write(text)
            env = {**os.environ, "GIT_CEILING_DIRECTORIES": os.path.dirname(root), "PYTHONDONTWRITEBYTECODE": "1"}
            if cwd_git:
                subprocess.run(["git", "init", "-q"], cwd=root, env=env, check=True)
            p = subprocess.run([sys.executable, scripts[name], *args.replace("{root}", root).split()], cwd=root, env=env,
                               input=stdin, capture_output=True, text=True, timeout=120)
            return p.returncode, p.stdout + p.stderr

    for name in ("tenant_scope_check.py", "derived_numbers.py", "ci_cost_lint.py", "reaper_lint.py"):
        code, out = go(name, "{root}", {"photo.png": "x"})
        yield f"{name}: a root below .git/ holds its files", code == 0 and "nothing checked" not in out
        code, out = go(name, "{root}", {".git": "gitdir: elsewhere\n"}, below="plain")
        yield f"{name}: a .git file is not a file to check", code == 2 and "nothing checked" in out
    sys.path.insert(0, os.path.join(SKILLS, "deep-code-review", "scripts"))
    from file_count import file_count
    with tempfile.TemporaryDirectory() as tmp:
        one = os.path.join(tmp, "a.txt")
        os.mkdir(os.path.join(tmp, ".git"))
        for path in (one, os.path.join(tmp, ".git", "HEAD")):
            with open(path, "w") as fh:
                fh.write("x")
        yield "file_count.py: a missing path gives 0", file_count(os.path.join(tmp, "missing")) == 0
        yield "file_count.py: one file gives 1", file_count(one) == 1
        yield "file_count.py: a .git folder is not entered", file_count(tmp) == 1
    code, out = go("derived_numbers.py", ".", {"a.md": "<!-- derived: files *.md -->9\n"}, cwd_git=True)
    yield "derived_numbers.py: an untracked claim is not 'not applicable'", code == 0 and "not applicable" not in out and "untracked" in out
    code, out = go("dependency_currency.py", "--root . --stdin", {"package.json": "{}\n"}, stdin="package.json\n")
    yield "dependency_currency.py: a manifest without dependencies", code == 0 and "not applicable" not in out and "no dependency" in out
    code, out = go("agent_workflow_injection.py", "", {"a.timer": "[Timer]\n", "a.service": "[Service]\nExecStart=true\n"}, stdin="a.timer\n")
    yield "agent_workflow_injection.py: a timer's service counts", code == 0 and "not applicable" not in out
    with tempfile.TemporaryDirectory() as tmp:
        root = os.path.realpath(tmp)
        with open(os.path.join(root, "pnpm-lock.yaml"), "w") as fh:
            fh.write("lockfileVersion: 9\n")
        env = {"PATH": "/usr/bin:/bin:/usr/sbin", "HOME": root, "TMPDIR": root, "DCR_USER_BIN": "", "REVIEW_OFFLINE": "1", "GIT_CEILING_DIRECTORIES": os.path.dirname(root)}
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "commit", "-qm", "sample"]):
            subprocess.run(["git", "-C", root, *args], env=env, check=True, capture_output=True)
        p = subprocess.run(["bash", os.path.join(SKILLS, "deep-code-review", "scripts", "review_checks.sh"), "--full"], cwd=root, env=env, capture_output=True, text=True, timeout=300)
        yield "review_checks.sh: a filter that matches no file prints no 'not applicable' line", "review_checks" in p.stdout + p.stderr and "not applicable: 0 of" not in p.stdout + p.stderr
    for name in ("invisible_chars.py", "dep_risk.py", "mcp_config_check.py", "pipefail_sigpipe.py", "agent_workflow_injection.py"):
        code, out = go(name, "", {"a.txt": "x\n"})
        yield f"{name}: an empty list on standard input ends with 2", code == 2 and "nothing checked: no paths on stdin" in out
    for name in ("vacuous_test_gate.py", "design_drift.py"):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GIT_CEILING_DIRECTORIES": os.path.dirname(os.path.realpath(tmp)), "PYTHONDONTWRITEBYTECODE": "1"}
            for args in (["init", "-q"], ["-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "commit", "-qm", "sample", "--allow-empty"]):
                subprocess.run(["git", "-C", tmp, *args], env=env, check=True, capture_output=True)
            p = subprocess.run([sys.executable, scripts[name], "--base", "HEAD"], cwd=tmp, env=env, capture_output=True, text=True, timeout=120)
            yield f"{name}: --base on a change without files ends with 0", p.returncode == 0
    code, out = go("ci_cost_lint.py", ". --advise", {"README.md": "x\n"})
    yield "ci_cost_lint.py: --advise keeps its verdict", code == 0 and "nothing to price" in out
    for name in ("design_drift.py", "lint_ui_slop.py"):
        code, out = go(name, ".", {"a.css": "a {}\n"})
        yield f"{name}: a UI file is scanned", code == 0 and "not applicable" not in out and "nothing checked" not in out
    code, out = go("vacuous_test_gate.py", "--changed test_a.py", {"test_a.py": "def test_a():\n    assert f()\n"})
    yield "vacuous_test_gate.py: a test file is read", code == 0 and not out
    with open(os.path.join(SKILLS, "deep-code-review", "templates", "pre-push-verify.sh"), encoding="utf-8") as fh:
        hook = fh.read()
    advice = NO_VERDICT["report, list, classifier or advice; no pass or fail"].split()
    yield "no script the pre-push hook runs is listed as giving no pass or fail", not [n for n in advice if f"{n}.py" in hook]


def main():
    scripts = listed()
    skipped = {n if "." in n else n + ".py" for names in NO_VERDICT.values() for n in names.split()}
    failures = [f"{n}: listed in an INDEX but in neither RUN nor NO_VERDICT" for n in sorted(set(scripts) - set(RUN) - skipped)]
    judged = sorted((n, p) for n, p in scripts.items() if n in RUN)
    with ThreadPoolExecutor(8) as pool:
        bad = [row for rows in pool.map(silent_pass, judged) for row in rows]
    failures += [f"{n}: {why}" for n, why in bad]
    single = list(cases(scripts))
    failures += [label for label, ok in single if not ok]

    lint = os.path.join(SKILLS, "communication-structure", "scripts", "comms_lint.py")
    alias, plain = (subprocess.run([sys.executable, lint, "--kind", kind], input="Done: 2 of 2 tests pass.\n", capture_output=True, text=True)
                    for kind in ("comment", "message"))
    if (alias.returncode, alias.stdout) != (plain.returncode, plain.stdout):
        failures.append(f"comms_lint.py: --kind comment differs from --kind message (exit {alias.returncode})")

    for f in failures:
        print(f"FAIL {f}")
    total = len(judged) + len(single) + 1
    failed = len({n for n, _ in bad}) + sum(not ok for _, ok in single)
    failed += sum(f.startswith("comms_lint.py:") or "neither RUN" in f for f in failures)
    print(f"test_nothing_checked: {total - failed}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
