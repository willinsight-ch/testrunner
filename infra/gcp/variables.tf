variable "project_id" {
  description = "Google Cloud project for the test runner, e.g. willinsight-testrunner"
  type        = string
}

variable "region" {
  description = "Region for builds (Zurich by default)"
  type        = string
  default     = "europe-west6"
}

variable "trigger_location" {
  description = "Location of the Cloud Build triggers. GitHub-App triggers (1st gen) are 'global'."
  type        = string
  default     = "global"
}

variable "billing_account" {
  description = "Billing account id (XXXXXX-XXXXXX-XXXXXX) for the budget alarm"
  type        = string
}

variable "budget_usd" {
  description = "Monthly budget in USD; e-mail alerts at 50, 90 and 100 percent. Raising it needs an explicit change."
  type        = number
  default     = 5
  validation {
    condition     = var.budget_usd > 0 && var.budget_usd <= 50
    error_message = "budget_usd must be between 0 and 50 (raise this limit here on purpose if needed)."
  }
}

variable "repos" {
  description = <<-EOT
    The projects to test. Each needs a testrunner.toml in its root.
    name: short name, owner/repo on GitHub, base: target branch of the PRs,
    machine: Cloud Build machine type (E2_MEDIUM = default pool), timeout_min: whole build,
    mode: "on_demand" (run only after a "/gcbrun" comment on the PR, default) or "push" (every push).
  EOT
  type = list(object({
    name        = string
    owner       = string
    repo        = string
    base        = optional(string, "main")
    machine     = optional(string, "E2_MEDIUM")
    timeout_min = optional(number, 60)
    mode        = optional(string, "on_demand")
  }))
  validation {
    condition     = alltrue([for r in var.repos : can(regex("^[a-z0-9-]{1,40}$", r.name))])
    error_message = "repos[].name: 1-40 lowercase letters, digits or '-'."
  }
  validation {
    condition     = alltrue([for r in var.repos : contains(["on_demand", "push"], r.mode)])
    error_message = "repos[].mode: \"on_demand\" or \"push\"."
  }
}

variable "runner_ref" {
  description = "Git ref of willinsight-ch/testrunner that the builds install (tag or branch)"
  type        = string
  default     = "main"
}

variable "build_image" {
  description = "Container image for the test step: Node.js and Playwright browsers included; uv is installed on top"
  type        = string
  default     = "mcr.microsoft.com/playwright:v1.65.1-noble"
}
