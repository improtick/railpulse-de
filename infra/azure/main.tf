locals {
  base = "rpde-${var.env}" # names with dashes
  flat = "rpde${var.env}"  # names without dashes (storage accounts)
  tags = {
    project     = "railpulse-de"
    env         = var.env
    owner       = var.owner
    cost-center = "student"
    managed-by  = "terraform"
  }
}

data "azurerm_client_config" "current" {}

resource "azurerm_resource_group" "main" {
  name     = "${local.base}-rg"
  location = var.location
  tags     = local.tags
}

module "lake" {
  source         = "./modules/lake"
  name           = "${local.flat}lake${var.suffix}"
  resource_group = azurerm_resource_group.main.name
  location       = var.location
  tags           = local.tags
}

module "key_vault" {
  source          = "./modules/key_vault"
  name            = "${local.base}-kv-${var.suffix}"
  resource_group  = azurerm_resource_group.main.name
  location        = var.location
  tenant_id       = data.azurerm_client_config.current.tenant_id
  admin_object_id = data.azurerm_client_config.current.object_id
  tags            = local.tags
}

module "monitoring" {
  source         = "./modules/monitoring"
  name_prefix    = local.base
  resource_group = azurerm_resource_group.main.name
  location       = var.location
  tags           = local.tags
}

module "streaming" {
  source         = "./modules/streaming"
  count          = var.eventhubs_enabled ? 1 : 0
  name           = "${local.base}-ehns-${var.suffix}"
  resource_group = azurerm_resource_group.main.name
  location       = var.location
  tags           = local.tags
}

module "postgres" {
  source         = "./modules/postgres"
  count          = var.postgres_enabled ? 1 : 0
  name           = "${local.base}-pg-${var.suffix}"
  resource_group = azurerm_resource_group.main.name
  location       = var.location
  key_vault_id   = module.key_vault.id
  my_ip          = var.my_ip
  tags           = local.tags
  depends_on     = [module.key_vault] # admin needs Secrets Officer before writing the password
  sku_name       = var.postgres_sku
}

module "ingest_function" {
  source                 = "./modules/ingest_function"
  name_prefix            = local.base
  flat_prefix            = local.flat
  suffix                 = var.suffix
  resource_group         = azurerm_resource_group.main.name
  location               = var.location
  lake_account_id        = module.lake.account_id
  lake_account_name      = module.lake.account_name
  key_vault_id           = module.key_vault.id
  key_vault_uri          = module.key_vault.uri
  appinsights_connection = module.monitoring.appinsights_connection_string
  eventhub_enabled       = var.eventhubs_enabled
  eventhub_namespace_id  = var.eventhubs_enabled ? module.streaming[0].namespace_id : null
  eventhub_fqdn          = var.eventhubs_enabled ? module.streaming[0].fqdn : ""
  tags                   = local.tags
}

module "databricks_workspace" {
  source          = "./modules/databricks_workspace"
  name_prefix     = local.base
  resource_group  = azurerm_resource_group.main.name
  location        = var.location
  lake_account_id = module.lake.account_id
  tags            = local.tags
}

# GitHub Actions logs in with OIDC as this identity (ADR-0013). It needs no Azure role:
# it only exchanges its token for one that Databricks accepts (infra/databricks grants).
module "cicd" {
  source            = "./modules/cicd"
  name              = "${local.base}-cicd-id"
  resource_group    = azurerm_resource_group.main.name
  location          = var.location
  tags              = local.tags
  github_repository = var.github_repository
  github_owner_id   = var.github_owner_id
  github_repo_id    = var.github_repo_id
}

# Spend guard: alerts at 25/50/75 % of the credit, plus a forecast warning at 90 %.
resource "azurerm_consumption_budget_subscription" "credit" {
  name            = "${local.base}-budget"
  subscription_id = "/subscriptions/${var.subscription_id}"
  amount          = var.budget_amount_usd
  time_grain      = "Monthly"

  time_period {
    start_date = var.budget_start_date
  }

  dynamic "notification" {
    for_each = [25, 50, 75]
    content {
      enabled        = true
      threshold      = notification.value
      operator       = "GreaterThanOrEqualTo"
      threshold_type = "Actual"
      contact_emails = [var.alert_email]
    }
  }

  notification {
    enabled        = true
    threshold      = 90
    operator       = "GreaterThanOrEqualTo"
    threshold_type = "Forecasted"
    contact_emails = [var.alert_email]
  }
}

# The claims CDC extract runs on the laptop next to the "on-prem" database and writes
# to raw as the signed-in admin (az login), so the admin may write blobs in the lake.
resource "azurerm_role_assignment" "admin_lake" {
  scope                = module.lake.account_id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = data.azurerm_client_config.current.object_id
}

# The bronze stream reads Event Hubs as the Access Connector (UC service credential rpde_eventhubs).
resource "azurerm_role_assignment" "dbx_eventhubs" {
  count                = var.eventhubs_enabled ? 1 : 0
  scope                = module.streaming[0].namespace_id
  role_definition_name = "Azure Event Hubs Data Receiver"
  principal_id         = module.databricks_workspace.access_connector_principal_id
}
