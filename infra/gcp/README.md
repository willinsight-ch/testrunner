# testrunner on Google Cloud Build (Terraform)

Sets up a Google Cloud project so that pull requests of the listed repositories are tested in Google Cloud Build
as `base + branch`, with no machine of your own running. The check mark on the pull request comes from the
Google Cloud Build GitHub App. No GitHub Actions, no key files.

## What gets created

| Resource | Purpose |
|---|---|
| APIs: Cloud Build, Billing Budgets, Logging, IAM | needed by the rest |
| Service account `testrunner-build` | builds run as this account; it may only write logs, no key file |
| Trigger `testrunner-<name>` per repository | tests a pull request to `base` (see *When a run starts*) |
| Trigger `testrunner-<name>-run` per repository | tests a commit pushed to a branch `gcbrun/<anything>` |
| Monthly budget with alerts at 50, 90 and 100 % | e-mail alert only; it does **not** stop builds |

Adding a repository is one more entry under `repos` in `terraform.tfvars`. The repository only needs a
`testrunner.toml` in its root.

## When a run starts

Runs cost build minutes, so by default nothing runs on every push:

- **Comment:** an owner or collaborator comments `/gcbrun` on the pull request (again after each new push).
- **Run branch:** push the pull request's head commit to a branch with the run prefix:

  ```bash
  git push origin <head-sha>:refs/heads/gcbrun/<name>
  ```

  The result is reported on that commit, so it shows on the pull request whose head it is. Delete the branch
  afterwards. This suits automated agents that cannot post the comment. Set `run_prefix = ""` to turn it off.
- **Every push:** set `mode = "push"` for the repository. Simple, but costs add up quickly on busy repositories.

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

## Costs

Cloud Build charges per build minute, with a monthly free allowance on the default machine type. Check the
current numbers on the [Cloud Build pricing page](https://cloud.google.com/build/pricing) before you set it up.
The budget only sends e-mails; it does not stop builds.

## Notes

- If you run Terraform on Windows, the build script is still sent with Unix line endings (`.gitattributes` and
  a safeguard in `main.tf`).
- `.terraform.lock.hcl` contains provider hashes for Linux and Windows.
