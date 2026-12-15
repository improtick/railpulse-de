variable "name_prefix" { type = string }
variable "resource_group" { type = string }
variable "location" { type = string }
variable "lake_account_id" { type = string }
variable "sku" {
  description = "premium, or trial (14 days free DBUs) if your subscription offers it."
  type        = string
  default     = "premium"
}
variable "tags" { type = map(string) }
