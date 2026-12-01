terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  # Uses the identity of whoever runs Terraform (Cloud Shell: your Google login). No key files.
  user_project_override = true
  billing_project       = var.project_id
}
