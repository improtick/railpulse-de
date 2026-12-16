# The GitHub Actions identity (Azure managed identity, infra/azure module "cicd") as a
# Databricks service principal. It deploys and runs prod, and builds pull-request copies
# in throwaway rpde_dev.ci_* schemas. Least privilege: nothing on dev data beyond that.
locals {
  cicd_app_id = local.az.cicd_client_id
}

resource "databricks_service_principal" "cicd" {
  application_id        = local.cicd_app_id
  display_name          = "rpde-cicd"
  workspace_access      = true # bundle files live in its workspace folder
  databricks_sql_access = true # dbt runs on the SQL warehouse
}

# Prod: full rights inside its own catalog, so CD can create and replace every table.
resource "databricks_grant" "cicd_prod" {
  catalog    = databricks_catalog.env["prod"].name
  principal  = databricks_service_principal.cicd.application_id
  privileges = ["ALL_PRIVILEGES"]
}

# Dev: pull requests build into their own ci_pr_<number>_* schemas and drop them after.
resource "databricks_grant" "cicd_dev" {
  catalog    = databricks_catalog.env["dev"].name
  principal  = databricks_service_principal.cicd.application_id
  privileges = ["USE_CATALOG", "CREATE_SCHEMA"]
}

# Shared raw landing zone: prod bronze reads the same files as dev (ADR-0003).
resource "databricks_grant" "cicd_raw" {
  catalog    = databricks_catalog.raw.name
  principal  = databricks_service_principal.cicd.application_id
  privileges = ["USE_CATALOG", "USE_SCHEMA", "READ_VOLUME"]
}

# The prod train-events stream reads Event Hubs through the UC service credential.
resource "databricks_grant" "cicd_eventhubs" {
  credential = databricks_credential.eventhubs.name
  principal  = databricks_service_principal.cicd.application_id
  privileges = ["ACCESS"]
}

# Silver pseudonymises claims PII with the salt (ADR-0009).
resource "databricks_secret_acl" "cicd_salt" {
  scope      = databricks_secret_scope.rpde.name
  principal  = databricks_service_principal.cicd.application_id
  permission = "READ"
}

resource "databricks_permissions" "warehouse" {
  sql_endpoint_id = databricks_sql_endpoint.dbt.id
  access_control {
    service_principal_name = databricks_service_principal.cicd.application_id
    permission_level       = "CAN_USE"
  }
}

# Pull-request checks copy one sample day of dev bronze into their ci_* schema; reading
# is all they need here (the same rows the identity already reads in prod).
resource "databricks_grant" "cicd_dev_bronze" {
  schema     = "${databricks_catalog.env["dev"].name}.${databricks_schema.layer["dev.bronze"].name}"
  principal  = databricks_service_principal.cicd.application_id
  privileges = ["USE_SCHEMA", "SELECT"]
}
