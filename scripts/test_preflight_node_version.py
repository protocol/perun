"""measure_preflight.py warns when the local Node major differs from the one the project pins."""
import os, subprocess, sys, tempfile, unittest

P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude/skills/deep-code-review/scripts/measure_preflight.py")


def run(files, local="v22.3.0"):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "node_modules"))
    os.makedirs(os.path.join(d, "bin"))
    files = dict(files, **{"package-lock.json": '{"packages":{}}', "node_modules/.package-lock.json": '{"packages":{}}',
                           "bin/node": "#!/bin/sh\necho %s\n" % local})
    for name, text in files.items():
        with open(os.path.join(d, name), "w") as f:
            f.write(text)
    os.chmod(os.path.join(d, "bin", "node"), 0o755)
    env = dict(os.environ, PATH=os.path.join(d, "bin") + os.pathsep + os.environ["PATH"])
    r = subprocess.run([sys.executable, P, "--root", d], capture_output=True, text=True, env=env)
    return r.returncode, r.stdout


class T(unittest.TestCase):
    def test_release_image_differs(self):
        rc, out = run({"Dockerfile": "FROM node:24 AS build\nFROM --platform=linux/amd64 node:20.11-alpine\n"})
        self.assertEqual(rc, 0)  # a warning, never a failure
        self.assertIn("WARNING: local Node 22 differs from Node 20 in Dockerfile", out)

    def test_nvmrc_differs(self):
        self.assertIn("Node 20 in .nvmrc", run({".nvmrc": "v20.1.0\n"})[1])

    def test_same_or_unpinned_is_silent(self):
        for files in ({}, {".nvmrc": "22\n"}, {".nvmrc": "lts/*\n"}, {"Dockerfile": "FROM node:22-slim\n"},
                      {"Dockerfile": "FROM node:20 AS build\nFROM node:22\n"}):
            self.assertNotIn("WARNING", run(files)[1], files)


if __name__ == "__main__":
    unittest.main()
