# OLTP source for simulated compensation claims (Fahrgastrechte). Smallest burstable SKU.
resource "random_password" "admin" {
  length           = 32
  special          = true
  override_special = "-_.~" # URL/JDBC-safe
}

resource "azurerm_postgresql_flexible_server" "this" {
  name                          = var.name
  resource_group_name           = var.resource_group
  location                      = var.location
  version                       = "17"
  sku_name                      = var.sku_name
  storage_mb                    = 32768
  backup_retention_days         = 7
  administrator_login           = "rpdeadmin"
  administrator_password        = random_password.admin.result
  public_network_access_enabled = true
  tags                          = var.tags

  authentication {
    password_auth_enabled = true
  }
}

resource "azurerm_postgresql_flexible_server_database" "claims" {
  name      = "claims"
  server_id = azurerm_postgresql_flexible_server.this.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# 0.0.0.0 = "allow Azure services" (Function, Databricks serverless). Plus your own IP.
resource "azurerm_postgresql_flexible_server_firewall_rule" "azure_services" {
  name             = "allow-azure-services"
  server_id        = azurerm_postgresql_flexible_server.this.id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "0.0.0.0"
}

resource "azurerm_postgresql_flexible_server_firewall_rule" "me" {
  name             = "allow-my-ip"
  server_id        = azurerm_postgresql_flexible_server.this.id
  start_ip_address = var.my_ip
  end_ip_address   = var.my_ip
}

resource "azurerm_key_vault_secret" "admin_password" {
  name         = "pg-admin-password"
  value        = random_password.admin.result
  key_vault_id = var.key_vault_id
}
