"""A variable that is only printed is not a variable run as a command.

Only command text is classified; nothing here is executed."""
import os
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "skills", "agentic-delivery", "scripts"))
import destructive_guard as dg  # noqa: E402

SET = 'for c in a b; do\n  t=$(printf "%s\\n" "$c" | git cat-file --batch-check)\n  '


class PrintedVariable(unittest.TestCase):
    def test_printed_variable_is_allowed(self):
        for use in ('[ "$t" = "$x" ] && echo "same ($t)"', 'echo "$c|$t"', "printf '%s\\n' \"$c {$t}\" >&2"):
            self.assertEqual(dg.check(SET + use + "\ndone"), "", use)

    def test_printed_into_a_data_file_is_allowed(self):
        body = SET + 'echo "$c|$t" >> "$out"\ndone'
        self.assertEqual(dg.check("cat > a.sh <<'EOF'\n#!/bin/bash\n" + body + "\nEOF\nbash a.sh; cut -d'|' -f1 r.txt"), "")

    def test_quoted_assignment_and_a_data_file_read_later_are_allowed(self):
        for c in ('t="$(printf "%s\\n" "$c" | cut -c1-8)"; echo "$c|$t"', SET + 'echo "$c|$t" >> job\ndone\nsort job | uniq -c; cat job'):
            self.assertEqual(dg.check(c), "", c)

    def test_run_or_passed_on_stays_denied(self):
        for use in ('$t', '"$t"', '($t)', 'echo x; "$t"', 'echo "x; $t" | sh', 'echo "x; $t" > f; . ./f', 'echo "x; $t" > f; chmod +x f; ./f', 'echo "x; $t" > f; ./f',
                    'echo "$(cd d; $t)"', 'eval "cd d; $t"', 'bash -c "cd d; $t"', 'printf -v c "x;$t"; $c',
                    "echo '\"'; $t; echo '\"'"):
            self.assertTrue(dg.check(SET + use + "\ndone"), use)
        for run in ('job', '(job)', 'env A=1 job', 'nohup job &', 'x=$(job)', 'if true; then . ./job; fi'):
            self.assertTrue(dg.check(SET + 'echo "x; $t" >> job\ndone\n' + run), run)
        self.assertTrue(dg.check(SET + 'echo "x; $t"\ndone | sh'))
        self.assertTrue(dg.check("cat > a.sh <<'EOF'\n" + SET + 'echo "x" >> "$out"\n$t\ndone\nEOF\nbash a.sh'))


if __name__ == "__main__":
    unittest.main()
