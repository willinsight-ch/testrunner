# testrunner on Google Cloud Build (Terraform)

Sets up a Google Cloud project so that commits of the listed repositories are tested in Google Cloud Build,
with no machine of your own running. The check mark on the pull request comes from the
Google Cloud Build GitHub App. No GitHub Actions, no key files.

## What gets created

| Resource | Purpose |
|---|---|
| APIs: Cloud Build, Billing Budgets, Logging, IAM | needed by the rest |
| Service account `testrunner-build` | builds run as this account; it may only write logs, no key file |
| Trigger `testrunner-<name>` per repository | tests the head commit of a pull request to `base` (see *When a run starts*) |
| Trigger `testrunner-<name>-run` per repository | tests a commit pushed to a branch `gcbrun/<anything>` |
| Monthly budget with alerts at 50, 90 and 100 % | e-mail alert only; it does **not** stop builds |

Adding a repository is one more entry under `repos` in `terraform.tfvars`. The repository only needs a
`testrunner.toml` in its root.

## When a run starts

Runs cost build minutes, so by default nothing runs on every push.

Cloud Build tests the commit it checked out **as it is**. Build steps get no GitHub credentials (only Cloud
Build's own checkout has them), so the cloud cannot fetch the base branch and merge by itself. To test a pull
request the way it would look after the merge (`base + branch`), push a merge commit to a run branch:

```bash
git fetch origin main <branch>
git switch --detach origin/<branch>
git merge --no-edit origin/main
git push origin HEAD:refs/heads/gcbrun/pr-<number>
```

The result is reported on that merge commit (read it with the GitHub checks API, e.g.
`repos/<owner>/<repo>/commits/<sha>/check-runs`). Delete the run branch afterwards. Set `run_prefix = ""` to turn
this trigger off.

Two more ways, both test the pull request's head commit only (without `main`):

- **Comment:** an owner or collaborator comments `/gcbrun` on the pull request (again after each new push).
- **Every push:** set `mode = "push"` for the repository. Costs add up quickly on busy repositories.

## Set up

The easiest place is Google Cloud Shell (<https://shell.cloud.google.com>): `gcloud` and `terraform` are
installed and you are already logged in. Any machine with both tools works too.

1. Get the code:

   ```bash
   git clone https://github.com/willinsight-ch/testrunner.git ~/testrunner
   ```

2. See what would be created (changes nothing):

   ```bash
   bash ~/testrunner/infra/gcp/setup.sh <project-id>
   ```

3. Create it (asks for `yes` before any change):

   ```bash
   bash ~/testrunner/infra/gcp/setup.sh <project-id> --apply
   ```

   On the way the script shows a link to connect the repositories through the Google Cloud Build GitHub App.
   Connect only the repositories you want to test. At the step *Create a trigger*, click **Done**: Terraform
   creates the triggers.

4. Remove it again (the project stays; triggers, service account and budget are removed):

   ```bash
   bash ~/testrunner/infra/gcp/setup.sh <project-id> --destroy
   ```

The script writes `terraform.tfvars` from [`terraform.tfvars.example`](terraform.tfvars.example) on the first
run. Edit `repos` and the budget there.

**Keep the Terraform state.** `terraform.tfstate` stays on the machine where you ran the setup and is not
committed. Without it Terraform can no longer change or remove what it created.

## Settings

| Variable | Default | Notes |
|---|---|---|
| `project_id` | | Google Cloud project for the runner |
| `billing_account` | | for the budget alert |
| `budget_currency` | `CHF` | must be the billing account's currency, otherwise Google rejects the budget (error 400) |
| `budget_amount` | `5` | monthly; above 50 needs a deliberate code change |
| `runner_ref` | `main` | git ref of this repository that builds install |
| `build_image` | `mcr.microsoft.com/playwright:v1.65.1-noble` | Node.js and Playwright browsers included; keep in line with the project's Playwright version |
| `repos[].base` | `main` | target branch of the pull requests |
| `repos[].mode` | `on_demand` | `on_demand` or `push` |
| `repos[].run_prefix` | `gcbrun/` | `""` turns the run branch trigger off |
| `repos[].machine` | `E2_MEDIUM` | Cloud Build machine type; larger ones are faster but cost more |
| `repos[].timeout_min` | `60` | whole build |

## Builds submitted by an orchestrator (optional)

An orchestrator such as Agent Engineering can test an exact commit itself, also a commit that is not on GitHub,
without a trigger and without write access to the repository. Turn it on in `terraform.tfvars`:

```hcl
orchestrator = {
  enabled  = true
  starters = ["user:you@example.com"]  # who may use the starter account by impersonation
}
state_bucket = true                     # optional: bucket for the Terraform state
```

| Resource | Purpose |
|---|---|
| Bucket `<project>-orchestrator-inputs` | git bundle, testrunner config and run script of one run; deleted after 7 days. The build account has no right on it; the build fetches its own inputs through short-lived signed URLs |
| Bucket `<project>-orchestrator-results` | results of each build; the build account may only create objects; kept at least 30 days (retention policy), deleted after 365 |
| Service account `testrunner-starter` | submits builds that run as `testrunner-build`, reads their logs and results; used by impersonation only (`gcloud --impersonate-service-account=...`), no key file |
| Bucket `<project>-tfstate` (if `state_bucket = true`) | versioned Terraform state |

The orchestrator brings its own build configuration (`gcloud builds submit --no-source --config ...`); this
module only provides the rights and the storage. Nothing changes for the triggers.

### Move the Terraform state

After the first apply with `state_bucket = true`, move the local state once:

```bash
cat > backend.tf <<EOF
terraform {
  backend "gcs" {
    bucket = "<project-id>-tfstate"
    prefix = "testrunner"
  }
}
EOF
terraform init -migrate-state
```

From then on any machine with `gcloud` and `terraform` (e.g. Cloud Shell) can change the setup. Keep `backend.tf`
next to your `terraform.tfvars`; neither is committed.

## Costs

Cloud Build charges per build minute, with a monthly free allowance on the default machine type. Check the
current numbers on the [Cloud Build pricing page](https://cloud.google.com/build/pricing) before you set it up.
The budget only sends e-mails; it does not stop builds.

## Notes

- If you run Terraform on Windows, the build script is still sent with Unix line endings (`.gitattributes` and
  a safeguard in `main.tf`).
- A full merge test inside the cloud would need a read-only GitHub token in Secret Manager. This module
  deliberately avoids stored secrets.
- `.terraform.lock.hcl` contains provider hashes for Linux and Windows.
