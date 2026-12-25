#!/usr/bin/env python3
"""Tests: privacy_guard reads a title, body or file option bundled after short options that take no value (`-sb "text"`), and still
allows a command that only mentions such a form. Offline; temp dirs only."""
import unittest

from test_privacy_guard import IDENT, Base, P

class Bundled(Base):
    def test_bundled_text_options_are_read(self):
        body = self.write("body.md", f"see {IDENT}\n")
        for cmd in (f"gh pr merge 5 -sb '{IDENT}'", f"gh pr merge 5 -st '{IDENT}'", f"gh pr create -dt '{IDENT}' -b ok",
                    f"gh pr review 5 -ab '{IDENT}'", f"gh pr review 5 -rb\"{IDENT}\"", f"gh pr merge 5 -sdF {body}",
                    f"gh pr comment 5 -eF {body}", f"gh issue create -wt ok -eb='{IDENT}'", f"gh release create v1 -dn '{IDENT}'",
                    f"gh pr close 5 -dc '{IDENT}'", f"gh label create bug -fd '{IDENT}'", f"gh pr -R o/r merge 5 -sb '{IDENT}'",
                    f"gh pr review 5 -cb '{IDENT}'", f"gh pr create -ft '{IDENT}'", f"gh pr merge 5 -mb '{IDENT}'", f"gh release create v1 -pn '{IDENT}'", f"gh pr comment 5 -wb '{IDENT}'",
                    f"gh pr merge 5 -sb \"$(cat <<'EOF'\n{IDENT}\nEOF\n)\""):
            self.denied(cmd)

    def test_a_value_that_looks_like_a_bundle_hides_nothing(self):
        body = self.write("body.md", f"see {IDENT}\n")
        for cmd in (f"gh label edit bug -cededed --description '{IDENT}'", f"gh label create -ccccccc '{IDENT}'", f"gh pr edit 5 -mweb --body-file {body} && git checkout -b x",
                    f"gh pr -R o/r edit 5 -mweb -b '{IDENT}'", f"gh pr merge 5 -sb ok --body '{IDENT}'"):
            self.denied(cmd)

    def test_a_mention_of_a_bundled_form_is_allowed(self):
        for cmd in (f"gh pr merge 5 -b 'write -sb text next time' && echo -sb '{IDENT}'", f"git commit -m 'gh pr merge -sb {IDENT}'",
                    f"gh pr merge 5 -s && echo -sb '{IDENT}'", f"gh pr comment 5 -b ok # -sb '{IDENT}'", f"curl -sd '{IDENT}' https://example.com",
                    f"gh pr merge 5 -sd; git commit -m '{IDENT}'"):
            self.allowed(cmd)

    def test_offsets_stay(self):
        import comms_guard as G
        self.assertEqual(P._unbundle(G, "gh pr merge 5 -sdb 'a -sb b'"), "gh pr merge 5   -b 'a -sb b'")
        self.assertEqual(P._unbundle(G, "gh pr merge 5 --squash -Ab x"), "gh pr merge 5 --squash -Ab x")


if __name__ == "__main__":
    unittest.main()
