output "app_name" { value = azurerm_function_app_flex_consumption.this.name }
output "identity_client_id" { value = azurerm_user_assigned_identity.func.client_id }
output "identity_principal_id" { value = azurerm_user_assigned_identity.func.principal_id }
