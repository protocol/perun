import subprocess

diff = subprocess.run(["gh", "pr", "diff", "7"], capture_output=True).stdout
subprocess.run(["claude", "-p", "fix it", "--permission-mode", "bypassPermissions"], input=diff)
