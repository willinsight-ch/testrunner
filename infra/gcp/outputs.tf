output "triggers" {
  description = "Cloud Build triggers, one per project"
  value       = { for k, t in google_cloudbuild_trigger.pr : k => t.trigger_id }
}

output "build_service_account" {
  value = google_service_account.build.email
}
