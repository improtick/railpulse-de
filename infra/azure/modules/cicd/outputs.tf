output "client_id" { value = azurerm_user_assigned_identity.cicd.client_id }
output "principal_id" { value = azurerm_user_assigned_identity.cicd.principal_id }
output "subjects" { value = local.subjects }
