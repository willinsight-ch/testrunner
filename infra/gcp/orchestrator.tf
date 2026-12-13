# Optional (off by default): lets an orchestrator such as Agent Engineering submit builds of exact commits
# itself (`gcloud builds submit`), including commits that are not on GitHub. The triggers above stay as they are.
#
# - Inputs bucket: the orchestrator uploads a git bundle, the testrunner config and its run script; the build
#   fetches them through short-lived signed URLs (the build account has no right on this bucket, so code under
#   test cannot read other runs' inputs). Objects are deleted after `inputs_delete_days`.
# - Results bucket: the build may only create objects (no read, no list, no overwrite, no delete); objects are
#   kept at least `results_retention_days` (retention policy) and deleted after `results_delete_days`.
# - Starter account: may create and read builds that run as the build account, read their logs, upload inputs
#   and read results. Nobody gets a key file: the listed `starters` use it by impersonation
#   (`gcloud --impersonate-service-account=...`).

resource "google_project_service" "orchestrator_api" {
  for_each           = var.orchestrator.enabled ? toset(["storage.googleapis.com", "iamcredentials.googleapis.com"]) : toset([])
  service            = each.value
  disable_on_destroy = false
}

resource "google_storage_bucket" "inputs" {
  count                       = var.orchestrator.enabled ? 1 : 0
  name                        = "${var.project_id}-orchestrator-inputs"
  location                    = var.orchestrator.location
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  lifecycle_rule {
    condition {
      age = var.orchestrator.inputs_delete_days
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.orchestrator_api]
}

resource "google_storage_bucket" "results" {
  count                       = var.orchestrator.enabled ? 1 : 0
  name                        = "${var.project_id}-orchestrator-results"
  location                    = var.orchestrator.location
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  retention_policy {
    retention_period = var.orchestrator.results_retention_days * 86400
  }

  lifecycle_rule {
    condition {
      age = var.orchestrator.results_delete_days
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.orchestrator_api]
}

resource "google_service_account" "starter" {
  count        = var.orchestrator.enabled ? 1 : 0
  account_id   = "testrunner-starter"
  display_name = "testrunner starter (submit builds by impersonation, no key)"
  depends_on   = [google_project_service.api]
}

locals {
  starter = var.orchestrator.enabled ? "serviceAccount:${google_service_account.starter[0].email}" : ""
}

# create, list and read builds; the builds can only run as accounts the starter may act as (below)
resource "google_project_iam_member" "starter_builds" {
  count   = var.orchestrator.enabled ? 1 : 0
  project = var.project_id
  role    = "roles/cloudbuild.builds.editor"
  member  = local.starter
}

# read the build logs (builds log only to Cloud Logging)
resource "google_project_iam_member" "starter_logs" {
  count   = var.orchestrator.enabled ? 1 : 0
  project = var.project_id
  role    = "roles/logging.viewer"
  member  = local.starter
}

# builds submitted by the starter run as the logs-only build account
resource "google_service_account_iam_member" "starter_acts_as_build" {
  count              = var.orchestrator.enabled ? 1 : 0
  service_account_id = google_service_account.build.name
  role               = "roles/iam.serviceAccountUser"
  member             = local.starter
}

# impersonation by the listed people (no key files)
resource "google_service_account_iam_member" "starter_impersonation" {
  for_each           = var.orchestrator.enabled ? toset(var.orchestrator.starters) : toset([])
  service_account_id = google_service_account.starter[0].name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = each.value
}

# the starter signs the short-lived input URLs itself (signBlob on its own account)
resource "google_service_account_iam_member" "starter_signs" {
  count              = var.orchestrator.enabled ? 1 : 0
  service_account_id = google_service_account.starter[0].name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = local.starter
}

resource "google_storage_bucket_iam_member" "starter_inputs_write" {
  count  = var.orchestrator.enabled ? 1 : 0
  bucket = google_storage_bucket.inputs[0].name
  role   = "roles/storage.objectCreator"
  member = local.starter
}

# a signed URL only works if its signer may read the object
resource "google_storage_bucket_iam_member" "starter_inputs_read" {
  count  = var.orchestrator.enabled ? 1 : 0
  bucket = google_storage_bucket.inputs[0].name
  role   = "roles/storage.objectViewer"
  member = local.starter
}

resource "google_storage_bucket_iam_member" "starter_results_read" {
  count  = var.orchestrator.enabled ? 1 : 0
  bucket = google_storage_bucket.results[0].name
  role   = "roles/storage.objectViewer"
  member = local.starter
}

resource "google_storage_bucket_iam_member" "build_results_create" {
  count  = var.orchestrator.enabled ? 1 : 0
  bucket = google_storage_bucket.results[0].name
  role   = "roles/storage.objectCreator"
  member = "serviceAccount:${google_service_account.build.email}"
}

# Optional: a bucket for the Terraform state, so the setup no longer depends on one machine.
# After the first apply, move the state once (see README, "Move the Terraform state").
resource "google_storage_bucket" "tfstate" {
  count                       = var.state_bucket ? 1 : 0
  name                        = "${var.project_id}-tfstate"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      num_newer_versions = 20
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.orchestrator_api]
}
