# One user-assigned identity for the ingestion Function: created first, so its roles
# exist before the app starts (no chicken-and-egg with system-assigned identities).
resource "azurerm_user_assigned_identity" "func" {
  name                = "${var.name_prefix}-func-id"
  resource_group_name = var.resource_group
  location            = var.location
  tags                = var.tags
}

# Flex Consumption keeps the deployment package in a blob container.
resource "azurerm_storage_account" "deploy" {
  name                            = "${var.flat_prefix}func${var.suffix}"
  resource_group_name             = var.resource_group
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  allow_nested_items_to_be_public = false
  default_to_oauth_authentication = true
  tags                            = var.tags
}

resource "azurerm_storage_container" "deploy" {
  name               = "deploy"
  storage_account_id = azurerm_storage_account.deploy.id
}

locals {
  # least privilege: each role on the narrowest scope that works.
  # Keys are static (known at plan time); only the values come from other resources.
  all_roles = {
    deploy_blob = { scope = azurerm_storage_account.deploy.id, role = "Storage Blob Data Owner" }
    lake_blob   = { scope = var.lake_account_id, role = "Storage Blob Data Contributor" }
    kv_reader   = { scope = var.key_vault_id, role = "Key Vault Secrets User" }
    eh_sender   = { scope = var.eventhub_namespace_id, role = "Azure Event Hubs Data Sender" }
    # registers the TrainEvent schema on first publish; the group's Backward rule still
    # rejects incompatible versions
    eh_schema = { scope = var.eventhub_namespace_id, role = "Schema Registry Contributor" }
  }
  eh_roles = ["eh_sender", "eh_schema"]
  roles    = { for k, v in local.all_roles : k => v if !contains(local.eh_roles, k) || var.eventhub_enabled }
}

resource "azurerm_role_assignment" "func" {
  for_each             = local.roles
  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = azurerm_user_assigned_identity.func.principal_id
}

resource "azurerm_service_plan" "this" {
  name                = "${var.name_prefix}-func-plan"
  resource_group_name = var.resource_group
  location            = var.location
  os_type             = "Linux"
  sku_name            = "FC1" # Flex Consumption: pay per execution
  tags                = var.tags
}

resource "azurerm_function_app_flex_consumption" "this" {
  name                = "${var.name_prefix}-ingest-${var.suffix}"
  resource_group_name = var.resource_group
  location            = var.location
  service_plan_id     = azurerm_service_plan.this.id

  storage_container_type            = "blobContainer"
  storage_container_endpoint        = "${azurerm_storage_account.deploy.primary_blob_endpoint}${azurerm_storage_container.deploy.name}"
  storage_authentication_type       = "UserAssignedIdentity"
  storage_user_assigned_identity_id = azurerm_user_assigned_identity.func.id

  runtime_name           = "python"
  runtime_version        = "3.12"
  maximum_instance_count = 10 # upper bound only; idle instances cost nothing
  instance_memory_in_mb  = 512
  https_only             = true

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.func.id]
  }

  site_config {
    application_insights_connection_string = var.appinsights_connection
    minimum_tls_version                    = "1.2"
  }

  app_settings = {
    AZURE_CLIENT_ID                  = azurerm_user_assigned_identity.func.client_id # DefaultAzureCredential picks this identity
    AzureWebJobsStorage__accountName = azurerm_storage_account.deploy.name
    AzureWebJobsStorage__credential  = "managedidentity"
    AzureWebJobsStorage__clientId    = azurerm_user_assigned_identity.func.client_id
    KEY_VAULT_URI                    = var.key_vault_uri
    LAKE_ACCOUNT                     = var.lake_account_name
    RAW_CONTAINER                    = "raw"
    EVENTHUB_FQDN                    = var.eventhub_fqdn
  }

  # The provider always adds key-based AzureWebJobsStorage and DEPLOYMENT_STORAGE_CONNECTION_STRING
  # (azurerm issue #29993). Our storage has keys disabled, so the host must use the identity
  # settings above: `make function-settings` removes the two, and Terraform must not re-add them.
  lifecycle {
    ignore_changes = [
      app_settings["AzureWebJobsStorage"],
      app_settings["DEPLOYMENT_STORAGE_CONNECTION_STRING"],
    ]
  }

  tags       = var.tags
  depends_on = [azurerm_role_assignment.func]
}
