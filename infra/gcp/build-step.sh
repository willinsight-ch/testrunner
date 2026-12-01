# Runs inside Cloud Build for one pull request (passed to bash -c by main.tf).
# Cloud Build substitutes $_HEAD_BRANCH, $_BASE_BRANCH and $COMMIT_SHA; "$$" is a literal "$" for the shell.
# Tests «base + branch». The check mark on the PR comes from the Cloud Build GitHub App (the build's
# own result), so the exit code of testrunner is what counts.
set -euo pipefail
export PATH="$$HOME/.local/bin:$$PATH"
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
uv tool install --quiet "git+https://github.com/willinsight-ch/testrunner@$${RUNNER_REF}"
git config --global user.email testrunner@localhost
git config --global user.name testrunner
# Cloud Build checks out a shallow copy at the PR head; the merge needs history and the base branch.
# VERIFY on the first live run (PBI 6): that the checkout keeps its .git folder and origin can be fetched.
git fetch --quiet --unshallow origin || true
git fetch --quiet origin "+refs/heads/$_BASE_BRANCH:refs/remotes/origin/$_BASE_BRANCH" \
  "+refs/heads/$_HEAD_BRANCH:refs/remotes/origin/$_HEAD_BRANCH"
testrunner merge --no-fetch --base "$_BASE_BRANCH" --branch "$_HEAD_BRANCH" \
  --expect-head "$COMMIT_SHA" --worker "cloudbuild-$${PROJECT_NAME}" --results /workspace/.testrunner/runs
