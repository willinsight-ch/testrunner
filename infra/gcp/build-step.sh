# Step 2 inside Cloud Build (passed to bash -c by main.tf), for a pull request or a push to a run branch.
# fetch-step.sh has already fetched the history and both branches.
# The trigger sets BASE_BRANCH and HEAD_BRANCH in the environment; Cloud Build substitutes $COMMIT_SHA.
# "$$" is a literal "$" for the shell.
# Tests «base + branch». The check mark on the PR comes from the Cloud Build GitHub App (the build's
# own result), so the exit code of testrunner is what counts.
set -euo pipefail
export PATH="$$HOME/.local/bin:$$PATH"
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
uv tool install --quiet "git+https://github.com/willinsight-ch/testrunner@$${RUNNER_REF}"
git config --global user.email testrunner@localhost
git config --global user.name testrunner
testrunner merge --no-fetch --base "$${BASE_BRANCH}" --branch "$${HEAD_BRANCH}" \
  --expect-head "$COMMIT_SHA" --worker "cloudbuild-$${PROJECT_NAME}" --results /workspace/.testrunner/runs
