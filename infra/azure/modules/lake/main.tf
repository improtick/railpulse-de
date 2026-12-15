# ADLS Gen2 account: `raw` keeps source payloads unchanged (replay), `lake` is the
# managed storage root for the Unity Catalog catalogs (bronze/silver/gold Delta tables).
resource "azurerm_storage_account" "this" {
  name                            = var.name
  resource_group_name             = var.resource_group
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS" # demo data; ZRS/GRS in production
  account_kind                    = "StorageV2"
  is_hns_enabled                  = true # hierarchical namespace = ADLS Gen2
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  shared_access_key_enabled       = false # Entra ID only
  allow_nested_items_to_be_public = false
  default_to_oauth_authentication = true
  tags                            = var.tags
}

resource "azurerm_storage_container" "this" {
  for_each           = toset(["raw", "lake"])
  name               = each.key
  storage_account_id = azurerm_storage_account.this.id
}

# Raw files are rarely read after a few weeks: move them to Cool to cut storage cost.
resource "azurerm_storage_management_policy" "raw_tiering" {
  storage_account_id = azurerm_storage_account.this.id

  rule {
    name    = "raw-to-cool-after-30d"
    enabled = true
    filters {
      blob_types   = ["blockBlob"]
      prefix_match = ["raw/"]
    }
    actions {
      base_blob {
        tier_to_cool_after_days_since_modification_greater_than = 30
      }
    }
  }
}
