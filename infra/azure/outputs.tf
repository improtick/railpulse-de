# Read by infra/databricks via terraform_remote_state and by later segments.
output "resource_group" { value = azurerm_resource_group.main.name }
output "location" { value = var.location }
output "lake_account_name" { value = module.lake.account_name }
output "key_vault_name" { value = module.key_vault.name }
output "key_vault_uri" { value = module.key_vault.uri }
output "key_vault_id" { value = module.key_vault.id }
output "function_app_name" { value = module.ingest_function.app_name }
output "function_identity_client_id" { value = module.ingest_function.identity_client_id }
output "postgres_fqdn" { value = var.postgres_enabled ? module.postgres[0].fqdn : "" }
output "postgres_admin_user" { value = var.postgres_enabled ? module.postgres[0].admin_user : "" }
output "eventhub_fqdn" { value = var.eventhubs_enabled ? module.streaming[0].fqdn : "" }
output "databricks_workspace_url" { value = module.databricks_workspace.workspace_url }
output "databricks_workspace_resource_id" { value = module.databricks_workspace.workspace_id }
output "databricks_access_connector_id" { value = module.databricks_workspace.access_connector_id }
output "tenant_id" { value = data.azurerm_client_config.current.tenant_id }
output "cicd_client_id" { value = module.cicd.client_id }
