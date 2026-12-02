# Runs inside Cloud Build (passed to bash -c by main.tf) and tests the checked-out commit as it is.
# Build steps get no GitHub credentials (only Cloud Build's own checkout has them), so the cloud cannot
# fetch the base branch and merge. To test «base + branch», push a merge commit to a run branch
# (see README). "$$" is a literal "$" for the shell.
# The check mark comes from the Cloud Build GitHub App (the build's own result), so the exit code counts.
set -euo pipefail
export PATH="$$HOME/.local/bin:$$PATH"
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
uv tool install --quiet "git+https://github.com/willinsight-ch/testrunner@$${RUNNER_REF}"
# Not the last command on purpose: bash would exec it and make it PID 1 of the container, and a PID 1 that
# does not reap orphans leaves stopped dev servers as zombies (they then block the next step's server).
rc=0
testrunner run --worker "cloudbuild-$${PROJECT_NAME}" --results /workspace/.testrunner/runs || rc=$$?
exit "$$rc"
