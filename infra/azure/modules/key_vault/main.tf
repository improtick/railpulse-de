# RBAC mode: access is granted with Azure roles, auditable like every other resource.
resource "azurerm_key_vault" "this" {
  name                       = var.name
  resource_group_name        = var.resource_group
  location                   = var.location
  tenant_id                  = var.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  soft_delete_retention_days = 7
  purge_protection_enabled   = false # allows teardown + rebuild with the same name
  tags                       = var.tags
}

# You (the deployer) manage secrets; workloads only read them (see ingest_function).
resource "azurerm_role_assignment" "admin_secrets_officer" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = var.admin_object_id
}
