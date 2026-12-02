locals {
  apis = [
    "cloudbuild.googleapis.com",
    "billingbudgets.googleapis.com",
    "logging.googleapis.com",
    "iam.googleapis.com",
  ]
}

resource "google_project_service" "api" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

# The builds run as this account. It may only write logs: no project rights, no key files.
resource "google_service_account" "build" {
  account_id   = "testrunner-build"
  display_name = "testrunner builds (logs only)"
  depends_on   = [google_project_service.api]
}

resource "google_project_iam_member" "build_logs" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.build.email}"
}

locals {
  # CRLF-safe: a Windows checkout may have changed the line endings.
  build_step = replace(file("${path.module}/build-step.sh"), "\r", "")
  repos      = { for r in var.repos : r.name => r }
}

# Trigger 1 per project: tests the head commit of a pull request to `base` as it is (branch only).
# The check mark on the PR comes from the Google Cloud Build GitHub App itself.
resource "google_cloudbuild_trigger" "pr" {
  for_each = local.repos

  name            = "testrunner-${each.key}"
  description     = "testrunner: ${each.value.owner}/${each.value.repo} pull requests (head commit)"
  location        = var.trigger_location
  service_account = google_service_account.build.id
  tags            = ["testrunner", each.key]

  github {
    owner = each.value.owner
    name  = each.value.repo
    pull_request {
      # on_demand: a run starts only when an owner or collaborator comments "/gcbrun" on the PR
      # (again after each new push). push: every push to the PR starts a run (costs add up fast).
      branch          = "^${each.value.base}$"
      comment_control = each.value.mode == "push" ? "COMMENTS_ENABLED_FOR_EXTERNAL_CONTRIBUTORS_ONLY" : "COMMENTS_ENABLED"
    }
  }

  build {
    timeout = "${each.value.timeout_min * 60}s"
    tags    = ["testrunner", each.key]

    step {
      id         = "testrunner"
      name       = var.build_image
      entrypoint = "bash"
      args       = ["-c", local.build_step]
      env = [
        "RUNNER_REF=${var.runner_ref}",
        "PROJECT_NAME=${each.key}",
      ]
    }

    options {
      machine_type = each.value.machine == "E2_MEDIUM" ? null : each.value.machine
      logging      = "CLOUD_LOGGING_ONLY"
    }
  }

  depends_on = [google_project_service.api, google_project_iam_member.build_logs]
}

# Trigger 2 per project (on request, no comment needed): pushing a commit to a branch named
# «<run_prefix><anything>» tests that commit as it is. To test «base + branch», merge locally and push
# the merge commit:  git push origin HEAD:refs/heads/gcbrun/<name>
# The result is reported on that commit. Delete the branch afterwards.
resource "google_cloudbuild_trigger" "run_branch" {
  for_each = { for k, r in local.repos : k => r if r.run_prefix != "" }

  name            = "testrunner-${each.key}-run"
  description     = "testrunner: ${each.value.owner}/${each.value.repo} on request (push to ${each.value.run_prefix}*)"
  location        = var.trigger_location
  service_account = google_service_account.build.id
  tags            = ["testrunner", each.key]

  github {
    owner = each.value.owner
    name  = each.value.repo
    push {
      branch = "^${each.value.run_prefix}.+"
    }
  }

  build {
    timeout = "${each.value.timeout_min * 60}s"
    tags    = ["testrunner", each.key]

    step {
      id         = "testrunner"
      name       = var.build_image
      entrypoint = "bash"
      args       = ["-c", local.build_step]
      env = [
        "RUNNER_REF=${var.runner_ref}",
        "PROJECT_NAME=${each.key}",
      ]
    }

    options {
      machine_type = each.value.machine == "E2_MEDIUM" ? null : each.value.machine
      logging      = "CLOUD_LOGGING_ONLY"
    }
  }

  depends_on = [google_project_service.api, google_project_iam_member.build_logs]
}

data "google_project" "this" {}

resource "google_billing_budget" "monthly" {
  billing_account = var.billing_account
  display_name    = "testrunner ${var.project_id}"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }

  amount {
    specified_amount {
      currency_code = var.budget_currency
      units         = tostring(floor(var.budget_amount))
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.9
  }
  threshold_rules {
    threshold_percent = 1.0
  }

  depends_on = [google_project_service.api]
}
