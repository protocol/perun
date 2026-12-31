"""Ending a background process that the same command started is allowed; any other variable pid stays denied.

Only command text is classified; nothing here is executed."""
import os
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "skills", "agentic-delivery", "scripts")
sys.path.insert(0, SCRIPTS)
import destructive_guard as dg  # noqa: E402

FIND = "find / -name x 2>/dev/null & "


class OwnBackgroundPid(unittest.TestCase):
    def test_own_background_pid_is_allowed(self):
        for c in (FIND + "sleep 60; kill $!", FIND + "pid=$!; sleep 60; kill $pid",
                  FIND + "p=$!; (sleep 60; kill -TERM \"${p}\") & wait $p",
                  FIND + "P=$!\nfor i in 1 2; do kill -0 $P || break; done\nkill \"$P\" 2>/dev/null || true",
                  FIND + "p=$!; ( sleep 60 && kill \"$p\" ) & w=$!; wait $p; kill $w",
                  "bash t.sh a.lock 3 > t.h & h=$!; sleep 1; kill -9 $h",
                  "cat l | while IFS= read -r f; do :; done &\np=$!; (sleep 9; kill $p) & wait $p"):
            self.assertEqual(dg.check(c), "", c)

    def test_any_other_value_stays_denied(self):
        for c in ("kill $pid", "pid=$(pgrep find); kill $pid", FIND + "pid=$!; pid=$(pgrep x); kill $pid",
                  FIND + "pid=$!; read pid < f; kill $pid", FIND + "pid=$!; for pid in 1 2; do kill $pid; done",
                  "kill $pid; " + FIND + "pid=$!", "false && pid=$!; kill $pid", "(x & pid=$!); kill $pid",
                  "echo '; pid=$!'; kill $pid", FIND + "pid=$!; kill -- -$pid", FIND + "pid=$!; kill $pid $other",
                  FIND + "pid=$!; : ${pid:=1}; kill $pid", FIND + "pid=$!; eval x; kill $pid",
                  FIND + "pid=$!; ssh host \"kill $pid\"", FIND + "kill $!x$(pgrep x)", FIND + "p=$!; IFS=4; kill $p", FIND + "sleep 1; pkill find; kill $!"):
            self.assertTrue(dg.check(c), c)

    def test_a_printed_pid_and_closed_blocks_in_between_are_allowed(self):
        for c in (FIND + 'pid=$!; echo "pid: $pid"; sleep 5; kill $pid', "(" + FIND + "sleep 5; kill $!)", FIND + "(sleep 60; kill $!)",
                  FIND + "for i in 1 2; do sleep 1; done; kill $!", FIND + "if a; then b; else c; fi; echo ${x%(*}; kill $!",
                  "if a; then " + FIND + "sleep 4; kill $!; fi", FIND + "# it's up\nkill $!"):
            self.assertEqual(dg.check(c), "", c)

    def test_without_a_sure_job_of_this_shell_it_stays_denied(self):
        """zsh sets `$!` to 0 as long as this shell started no job, and `kill 0` ends the whole process group."""
        for c in ("kill $!", "kill -9 $!", "p=$!; kill $p", "p=$!; " + FIND + "kill $p", "a && b; kill $!", "a > l 2>&1; kill $!", "a &> l; kill $!", "a |& b; kill $!",
                  "(x &); kill $!", "y=$(x & a); kill $!", "y=`x & a`; kill $!", "{ x & }; kill $!", "f() { x & }; kill $!", "( x & a ${y%(*} ); kill $!", "x=$((5 & 3)); kill $!",
                  "if a; then x & fi; kill $!", "if a; then x & else kill $!; fi", "for i in 1 2; do x & done; kill $!", "p=$!; if a; then x & p=$!; fi; kill $p",
                  "case $1 in a) x & ;; b) kill $!;; esac", "case $1 in (a) x & ;; (b) kill $!;; esac", "case $1 in a) x & ;; esac; kill $!",
                  "cat > n <<'E'\nx &\nE\nkill $!", "echo 'x & y'; kill $!", "a # x & y\nkill $!", FIND + "bash -c 'kill $!'"):
            self.assertTrue(dg.check(c), c)

    def test_a_pid_the_outer_shell_fills_in_stays_denied(self):
        """Between double quotes and in a heredoc with an unquoted tag the outer shell writes its own `$!` before the inner one starts: 0 in zsh."""
        for c in ('bash -c "%s"', 'ssh host "%s"', 'eval "%s"', 'bash -c "cd $(pwd); %s"', "bash -c 'bash -c \"%s\"'", 'echo "$(a "b")"; r=$(sh -c "%s")', 'bash <<< "%s"',
                  "bash <<E\n%s\nE", "ssh host <<E\n%s\nE", "cat > t.sh <<E\n%s\nE\nbash t.sh", 'echo "%s" > t.sh; bash t.sh'):
            for job in ("x & sleep 5; kill $!", "x & p=$!; kill $p"):
                self.assertTrue(dg.check(c % job), c % job)
        for c in ("bash -c 'x & sleep 5; kill '$!", "bash -c 'x & sleep 5; kill '\"$!\"", "x & PPID=$!; kill $PPID", "x &\nRANDOM=$!\nkill $RANDOM"):
            self.assertTrue(dg.check(c), c)

    def test_a_pid_the_inner_shell_fills_in_is_allowed(self):
        for c in ("bash -c '%s'", "bash <<'E'\n%s\nE", "bash <<\\E\n%s\nE", "cat > t.sh <<'E'\n%s\nE\nbash t.sh", 'r="$(cd "$d" && %s)"; echo "$r"', 'r="$(printf %%s "$(%s)")"', 'r="`%s`"'):
            self.assertEqual(dg.check(c % "x & sleep 5; kill $!"), "", c)

    def test_the_usual_question_before_the_kill_is_allowed(self):
        for c in ("if kill -0 $p 2>/dev/null; then kill $p; fi", "while kill -0 $p; do sleep 1; done", "if ! kill -0 $p; then a; elif kill $p; then b; else kill -9 $p; fi",
                  "until ! kill -0 \"$p\"; do sleep 1; done"):
            self.assertEqual(dg.check(FIND + "p=$!; " + c), "", c)
            self.assertTrue(dg.check("p=$(pgrep x); " + c), c)

    def test_a_second_signal_or_a_changed_value_stays_denied(self):
        for c in ("kill -9 -1 $p", "kill -s KILL -1 $!", "p=$!0; kill $p", "p=$!$n; kill $p", "((p--)); kill $p", "((--p)); kill $p", "let p-=1; kill $p", 'echo "$[p--]"; kill $p',
                  'echo "${p:=1}"; kill $p', "if a; then . ./env; fi; kill $p", "docker exec -i c sh <<E\nkill $p\nE"):
            self.assertTrue(dg.check(FIND + "p=$!; " + c), c)

    def test_many_redirects_in_a_row_do_not_stall_the_guard(self):
        for c in ("x & kill $! ", "t=$(printf '%s\\n' a)\necho x "):
            subprocess.run([sys.executable, "-B", "-c", "import sys, destructive_guard as dg; dg.check(sys.argv[1])", c + ">a1" * 40 + " !"], cwd=SCRIPTS, timeout=20, check=True)


if __name__ == "__main__":
    unittest.main()
