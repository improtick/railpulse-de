variable "name" { type = string }
variable "resource_group" { type = string }
variable "location" { type = string }
variable "key_vault_id" { type = string }
variable "my_ip" { type = string }
variable "tags" { type = map(string) }
variable "sku_name" {
  description = "Server size; the smallest Burstable SKU your subscription offers in the region."
  type        = string
}
variable "postgres_sku" {
  description = "PostgreSQL Flexible Server SKU, e.g. B_Standard_B2s."
  type        = string
  default     = "B_Standard_B2s"
}
