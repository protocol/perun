#!/bin/sh
gh pr diff 7 | claude -p "explain it" --allowedTools "Read,Grep"
