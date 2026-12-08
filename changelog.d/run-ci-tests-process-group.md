run-ci-tests.sh: a test that outlived PERUN_TEST_TIMEOUT_S left its grandchildren running; they held the runner's stdout open, so a piped caller (a lane's `run-ci-tests.sh --affected | tail`, a captured tool call) waited for EOF long after the bound. Each test now runs in its own process group with stdin off the tty; the runner arms the alarm in the parent too (a tty-stopped test never acts on SIGALRM), TERMs then KILLs the group on the alarm or on INT/TERM/HUP/QUIT (re-raising the signal), and always KILLs the group after the test exits, so a leftover stdout-holding grandchild cannot hang a piped caller.

Regression test: scripts/ci-tests.d/run-ci-tests-timeout-group.sh.

Tests: run-ci-tests-timeout 12/12, run-ci-tests-timeout-group 4/4
