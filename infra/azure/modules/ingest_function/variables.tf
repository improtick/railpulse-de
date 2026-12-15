variable "name_prefix" { type = string }
variable "flat_prefix" { type = string }
variable "suffix" { type = string }
variable "resource_group" { type = string }
variable "location" { type = string }
variable "lake_account_id" { type = string }
variable "lake_account_name" { type = string }
variable "key_vault_id" { type = string }
variable "key_vault_uri" { type = string }
variable "appinsights_connection" {
  type      = string
  sensitive = true
}
variable "eventhub_enabled" {
  description = "Static flag so for_each keys are known at plan time."
  type        = bool
}
variable "eventhub_namespace_id" {
  type    = string
  default = null
}
variable "eventhub_fqdn" {
  type    = string
  default = ""
}
variable "tags" { type = map(string) }
