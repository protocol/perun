"""dependency_currency.Net: a host that a proxy or a sandbox refuses gets the three tries of one lookup, then it is not asked again in this run; a refusal that passes
within them, or one from a host that has answered, costs no other lookup; a proxy's own fault (5xx) is retried. No network, no real pause."""
import importlib.util
import io
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

P = Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/dependency_currency.py"
spec = importlib.util.spec_from_file_location("dependency_currency", P)
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)
A = [f"https://registry.example.com/{i}" for i in range(5)]
B = "https://osv.example.com/q"
NO = OSError("Tunnel connection failed: 403 Forbidden")


class Blocked(unittest.TestCase):
    def ask(self, why, urls=(*A, B)):
        """(requests sent, pauses, answers or error texts) of one lookup per url: five at one host, then one at another. why(number of the request,
        seconds since the start) gives the reason of a failure, or None for an answer. A pause only moves the clock."""
        sent, naps, said, now = [], [], [], [0.0]

        def send(req, timeout=0):
            sent.append(req.full_url)
            if (e := why(len(sent), now[0])):
                raise urllib.error.URLError(e)
            return io.BytesIO(b"ok")

        def nap(s):
            naps.append(s)
            now[0] += s
        net = dc.Net()
        with mock.patch.object(urllib.request, "urlopen", send), mock.patch.object(dc.time, "sleep", nap), mock.patch.object(dc.time, "time", lambda: now[0]):
            for u in urls:
                try:
                    said.append(net.get(u))
                except OSError as e:
                    said.append(str(e))
        return sent, naps, said

    def test_repeated_refusal_is_final(self):
        for why, word in ((NO, "Tunnel connection failed: 403"), (PermissionError(1, "Operation not permitted"), "PermissionError")):
            sent, naps, said = self.ask(lambda n, t: why)
            self.assertEqual((sent, naps), ([A[0]] * 3 + [B], [1.0, 2.0]))  # the pauses of one lookup in a run without any answer
            self.assertEqual(said, [f"registry.example.com: {word}"] * 5 + [f"osv.example.com: {word}"])

    def test_refusal_that_passes_loses_nothing(self):
        sent, naps, said = self.ask(lambda n, t: NO if t < 2.5 else None)
        self.assertEqual((said, naps), (["ok"] * 6, [1.0, 2.0]))

    def test_host_that_answered_is_not_shut(self):
        """A proxy with a limit on connections refuses some requests of a host that it lets through."""
        said = self.ask(lambda n, t: NO if n in (2, 3, 4, 5) else None)[2]
        self.assertEqual(said, ["ok", "registry.example.com: Tunnel connection failed: 403"] + ["ok"] * 4)

    def test_shut_host_says_nothing_of_others_once_one_answers(self):
        """One host answers, one is refused for good, one for a moment: only the second is lost."""
        said = self.ask(lambda n, t: NO if n in (2, 3, 4, 5) else None, (B, A[0], "https://eol.example.com/x"))[2]
        self.assertEqual(said, ["ok", "registry.example.com: Tunnel connection failed: 403", "ok"])

    def test_proxy_fault_is_retried(self):
        sent, naps, _ = self.ask(lambda n, t: OSError("Tunnel connection failed: 502 Bad Gateway"))
        self.assertEqual((sent, naps), ([u for u in A[:3] + [B] for _ in range(dc.TRIES)], [1.0, 2.0] * 4))


if __name__ == "__main__":
    unittest.main()
