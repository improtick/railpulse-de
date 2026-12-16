variable "subscription_id" {
  description = "Azure subscription that pays for the platform."
  type        = string
}

variable "location" {
  description = "Azure region. Student policy allows only southeastasia (ADR-0002)."
  type        = string
  default     = "southeastasia"
}

variable "env" {
  description = "Environment name used in resource names and tags."
  type        = string
  default     = "dev"
}

variable "suffix" {
  description = "Short unique suffix that makes global names (storage, Key Vault, ...) unique."
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9]{4}$", var.suffix))
    error_message = "suffix must be exactly 4 lowercase letters or digits."
  }
}

variable "owner" {
  description = "Owner tag."
  type        = string
}

variable "alert_email" {
  description = "Email for Azure budget alerts."
  type        = string
}

variable "budget_amount_usd" {
  description = "Monthly budget used for 25/50/75 % alerts."
  type        = number
  default     = 100
}

variable "budget_start_date" {
  description = "First day of the current month, RFC3339 (budget API requirement)."
  type        = string
  default     = "2026-12-01T00:00:00Z"
}

variable "eventhubs_enabled" {
  description = "Event Hubs is the only always-billed service; switch it off with one variable."
  type        = bool
  default     = true
}

variable "my_ip" {
  description = "Your public IP, allowed through the PostgreSQL firewall for local admin work."
  type        = string
}
variable "postgres_sku" {
  description = "PostgreSQL Flexible Server SKU, e.g. B_Standard_B2s."
  type        = string
  default     = "B_Standard_B2s"
}

variable "postgres_enabled" {
  description = "Create Azure PostgreSQL (true) or use the local Docker database (false)."
  type        = bool
  default     = false
}


variable "github_repository" {
  description = "GitHub repository that may deploy, as OWNER/NAME."
  type        = string
}

variable "github_owner_id" {
  description = "Numeric GitHub id of the repository owner (part of the OIDC subject)."
  type        = string
  validation {
    condition     = can(regex("^[0-9]+$", var.github_owner_id))
    error_message = "github_owner_id must be the numeric id, e.g. from api.github.com/repos/OWNER/NAME."
  }
}

variable "github_repo_id" {
  description = "Numeric GitHub id of the repository (part of the OIDC subject)."
  type        = string
  validation {
    condition     = can(regex("^[0-9]+$", var.github_repo_id))
    error_message = "github_repo_id must be the numeric id, e.g. from api.github.com/repos/OWNER/NAME."
  }
}
