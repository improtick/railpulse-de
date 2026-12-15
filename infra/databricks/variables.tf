variable "state_resource_group" {
  description = "Resource group of the Terraform state account (from bootstrap)."
  type        = string
  default     = "rpde-tfstate-rg"
}

variable "state_storage_account" {
  description = "Terraform state storage account name (rpdetfstate + suffix)."
  type        = string
}

variable "environments" {
  description = "One Unity Catalog catalog per environment; infra is shared (ADR-0003)."
  type        = list(string)
  default     = ["dev", "prod"]
}
