# Step 1 inside Cloud Build (passed to bash -c by main.tf): fetch the history and both branches.
# Runs in the gcr.io/cloud-builders/git image, which has the credential helper that the Cloud Build
# checkout configures for private repositories; the test image does not have it.
# The trigger sets BASE_BRANCH and HEAD_BRANCH; "$$" is a literal "$" for the shell.
set -euo pipefail
git fetch --quiet --unshallow origin || true
git fetch --quiet origin "+refs/heads/$${BASE_BRANCH}:refs/remotes/origin/$${BASE_BRANCH}" \
  "+refs/heads/$${HEAD_BRANCH}:refs/remotes/origin/$${HEAD_BRANCH}"
