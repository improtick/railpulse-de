# Access Connector = managed identity that Unity Catalog uses to read/write ADLS.
resource "azurerm_databricks_access_connector" "this" {
  name                = "${var.name_prefix}-dbx-ac"
  resource_group_name = var.resource_group
  location            = var.location
  tags                = var.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "lake" {
  scope                = var.lake_account_id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_databricks_access_connector.this.identity[0].principal_id
}

# Premium = Unity Catalog, serverless, column masks, audit logs.
resource "azurerm_databricks_workspace" "this" {
  name                        = "${var.name_prefix}-dbx"
  resource_group_name         = var.resource_group
  location                    = var.location
  sku                         = var.sku
  managed_resource_group_name = "${var.name_prefix}-dbx-managed-rg"
  tags                        = var.tags
}
