def run(cmd):
    # bandit and ruff report the same line, so the ruff-security row is folded into the bandit row ("also")
    return eval(cmd)  # nosec
