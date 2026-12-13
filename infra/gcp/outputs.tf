output "triggers" {
  description = "Cloud Build triggers per project (pull request, and run on push to run_prefix)"
  value = {
    for k, t in google_cloudbuild_trigger.pr : k => {
      pr  = t.trigger_id
      run = try(google_cloudbuild_trigger.run_branch[k].trigger_id, null)
    }
  }
}

output "build_service_account" {
  value = google_service_account.build.email
}

output "orchestrator" {
  description = "Starter account and buckets for builds submitted by an orchestrator (null when off)"
  value = var.orchestrator.enabled ? {
    starter_service_account = google_service_account.starter[0].email
    inputs_bucket           = google_storage_bucket.inputs[0].name
    results_bucket          = google_storage_bucket.results[0].name
  } : null
}

output "state_bucket" {
  value = var.state_bucket ? google_storage_bucket.tfstate[0].name : null
}
