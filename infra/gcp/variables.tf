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

variable "budget_currency" {
  description = "Currency of the budget. Must be the currency of the billing account (Google rejects others with error 400)."
  type        = string
  default     = "CHF"
  validation {
    condition     = can(regex("^[A-Z]{3}$", var.budget_currency))
    error_message = "budget_currency: three capital letters, e.g. CHF or USD."
  }
}

variable "budget_amount" {
  description = "Monthly budget in budget_currency; e-mail alerts at 50, 90 and 100 percent (an alarm, not a hard stop). Raising it above 50 needs an explicit change."
  type        = number
  default     = 5
  validation {
    condition     = var.budget_amount > 0 && var.budget_amount <= 50
    error_message = "budget_amount must be between 0 and 50 (raise this limit here on purpose if needed)."
  }
}

variable "repos" {
  description = <<-EOT
    The projects to test. Each needs a testrunner.toml in its root.
    name: short name, owner/repo on GitHub, base: target branch of the PRs,
    machine: Cloud Build machine type (E2_MEDIUM = default pool), timeout_min: whole build,
    mode: "on_demand" (run only after a "/gcbrun" comment on the PR, default) or "push" (every push),
    run_prefix: pushing a commit to a branch with this prefix starts a run without a comment ("" = off).
  EOT
  type = list(object({
    name        = string
    owner       = string
    repo        = string
    base        = optional(string, "main")
    machine     = optional(string, "E2_MEDIUM")
    timeout_min = optional(number, 60)
    mode        = optional(string, "on_demand")
    run_prefix  = optional(string, "gcbrun/")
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

variable "orchestrator" {
  description = <<-EOT
    Optional: lets an orchestrator (e.g. Agent Engineering) submit builds of exact commits itself.
    enabled: create the two buckets and the starter account (default false: nothing is created).
    starters: who may use the starter account by impersonation, e.g. ["user:me@example.com"]. No key files.
    location: bucket location. Retention/deletion in days.
  EOT
  type = object({
    enabled                = bool
    starters               = optional(list(string), [])
    location               = optional(string, "europe-west6")
    inputs_delete_days     = optional(number, 7)
    results_retention_days = optional(number, 30)
    results_delete_days    = optional(number, 365)
  })
  default = { enabled = false }
  validation {
    condition     = !var.orchestrator.enabled || length(var.orchestrator.starters) > 0
    error_message = "orchestrator.starters: at least one principal (e.g. \"user:me@example.com\") when enabled."
  }
  validation {
    condition     = alltrue([for s in var.orchestrator.starters : can(regex("^(user|group|serviceAccount):[^@\\s]+@[^@\\s]+$", s))])
    error_message = "orchestrator.starters: entries like \"user:me@example.com\"."
  }
  validation {
    condition     = var.orchestrator.results_delete_days > var.orchestrator.results_retention_days
    error_message = "results_delete_days must be larger than results_retention_days."
  }
}

variable "state_bucket" {
  description = "Create a versioned bucket <project_id>-tfstate for the Terraform state (move the state there once, see README)"
  type        = bool
  default     = false
}
