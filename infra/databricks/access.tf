# Who may read what (ADR-0014). Two kinds of groups:
# - role groups give access per layer: rpde_engineers (every layer), rpde_analysts (prod gold);
# - rpde_claims_restricted is an attribute group: it grants no table by itself, but the
#   column masks and row filters show personal data only to its members.
# They are account groups made once in the workspace UI (Settings > Identity and access),
# because Unity Catalog grants and is_account_group_member() only know account groups.
locals {
  group = {
    engineers = "rpde_engineers"
    analysts  = "rpde_analysts"
    claims    = "rpde_claims_restricted"
  }
}

# Mask and row-filter functions live here; dbt creates them (macros/governance.sql).
resource "databricks_schema" "governance" {
  for_each      = toset(var.environments)
  catalog_name  = databricks_catalog.env[each.key].name
  name          = "governance"
  comment       = "Column-mask and row-filter functions for personal data (ADR-0014)"
  force_destroy = true
}

# Engineers read every layer in every environment. Writes go through jobs and CD only.
resource "databricks_grant" "engineers" {
  for_each   = toset(var.environments)
  catalog    = databricks_catalog.env[each.key].name
  principal  = local.group.engineers
  privileges = ["USE_CATALOG", "USE_SCHEMA", "SELECT", "EXECUTE"]
}

# Analysts read only the prod star schema and metric views.
resource "databricks_grant" "analysts_catalog" {
  catalog    = databricks_catalog.env["prod"].name
  principal  = local.group.analysts
  privileges = ["USE_CATALOG"]
}

resource "databricks_grant" "analysts_gold" {
  schema     = "${databricks_catalog.env["prod"].name}.${databricks_schema.layer["prod.gold"].name}"
  principal  = local.group.analysts
  privileges = ["USE_SCHEMA", "SELECT"]
}

# The landing files hold personal data exactly as received and a volume cannot be masked,
# so only the PII group (and the pipelines) may read them.
resource "databricks_grant" "claims_raw" {
  catalog    = databricks_catalog.raw.name
  principal  = local.group.claims
  privileges = ["USE_CATALOG", "USE_SCHEMA", "READ_VOLUME"]
}
