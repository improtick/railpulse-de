terraform {
  required_version = ">= 1.17.0"

  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "1.147.1"
    }
    random = {
      source  = "hashicorp/random"
      version = "3.9.1"
    }
  }

  backend "azurerm" {}
}

# Separate stack: the workspace must exist before this provider can log in to it.
data "terraform_remote_state" "azure" {
  backend = "azurerm"
  config = {
    resource_group_name  = var.state_resource_group
    storage_account_name = var.state_storage_account
    container_name       = "tfstate"
    key                  = "azure.tfstate"
    use_azuread_auth     = true
  }
}

locals {
  az = data.terraform_remote_state.azure.outputs
}

provider "databricks" {
  host                        = local.az.databricks_workspace_url
  azure_workspace_resource_id = local.az.databricks_workspace_resource_id
  auth_type                   = "azure-cli" # your az login; CI uses OIDC later
}
