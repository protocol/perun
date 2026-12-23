#!/bin/sh
gh pr diff 7 | claude -p "fix it" --dangerously-skip-permissions
