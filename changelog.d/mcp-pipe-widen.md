### Fixed

- `mcp_config_check.py` now flags a server in `.mcp.json` whose command or args feed a curl or wget download to a shell (it checked hook commands only), and the pipe rule also matches `| /bin/bash`, `| env -i bash`, `| sudo -E bash`, `| /usr/bin/sudo bash`, `| busybox sh`, `| ksh`, one `| tee f` hop, `bash -c "$(curl ...)"` or backticks, `eval "$(curl ...)"` and `sh <(wget ...)`; `| bash-completion` and `echo bash $(curl ...)` do not match. The two approval leads fire only for `.claude/settings*.json`. Rule id `hook-pipe-shell` is unchanged.

### Added

- `mcp-auto-approve` lead for a settings file with `enableAllProjectMcpServers: true`, and `mcp-preapproved` lead for a non-empty `enabledMcpjsonServers` list. Tests in `scripts/test_mcp_pipe_widen.py`; `scripts/test_cost_advice.py` also unsets every upper-case lever env var so a host `LANE_TOOL_CAP` cannot leak in.
