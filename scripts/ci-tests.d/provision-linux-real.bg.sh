# The real downloads run only when the setup script or its real test changed, so a dead download site cannot block other PRs; no known base: they run.
if git diff --quiet "$(git merge-base origin/main HEAD)" HEAD -- .claude/skills/deep-code-review/scripts/provision_tools.sh scripts/test-provision-linux-real.sh scripts/ci-tests.d/provision-linux-real.bg.sh; then
  echo "SKIP - the setup script did not change"
else
  bash scripts/test-provision-linux-real.sh
fi
