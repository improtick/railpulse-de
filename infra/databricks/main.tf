locals {
  scheme   = "abfss" # ADLS Gen2 over TLS
  lake_url = "${local.scheme}://lake@${local.az.lake_account_name}.dfs.core.windows.net"
  raw_url  = "${local.scheme}://raw@${local.az.lake_account_name}.dfs.core.windows.net"
  layers   = ["bronze", "silver", "gold", "ops"]
  catalog_schemas = {
    for pair in setproduct(var.environments, local.layers) :
    "${pair[0]}.${pair[1]}" => { env = pair[0], layer = pair[1] }
  }
}

# Unity Catalog reaches ADLS only through this credential (the Access Connector identity).
resource "databricks_storage_credential" "lake" {
  name    = "rpde_lake_cred"
  comment = "Access Connector managed identity for the rpde lake account"
  azure_managed_identity {
    access_connector_id = local.az.databricks_access_connector_id
  }
}

resource "databricks_external_location" "raw" {
  name            = "rpde_raw"
  url             = "${local.raw_url}/"
  credential_name = databricks_storage_credential.lake.name
  comment         = "Raw zone: source payloads kept unchanged for replay"
  force_destroy   = true
}

resource "databricks_external_location" "lake" {
  name            = "rpde_lake"
  url             = "${local.lake_url}/"
  credential_name = databricks_storage_credential.lake.name
  comment         = "Managed storage root for rpde catalogs"
  force_destroy   = true
}

# Raw is shared by all environments, so it lives in its own read-mostly catalog.
resource "databricks_catalog" "raw" {
  name          = "rpde_raw"
  storage_root  = "${local.lake_url}/rpde_raw"
  comment       = "Landing zone exposed as an external volume over the raw container"
  force_destroy = true
  depends_on    = [databricks_external_location.lake]
}

resource "databricks_schema" "landing" {
  catalog_name  = databricks_catalog.raw.name
  name          = "landing"
  force_destroy = true
}

resource "databricks_volume" "raw" {
  catalog_name     = databricks_catalog.raw.name
  schema_name      = databricks_schema.landing.name
  name             = "raw"
  volume_type      = "EXTERNAL"
  storage_location = "${local.raw_url}/landing"
  comment          = "Files at raw/landing/SOURCE/... appear as /Volumes/rpde_raw/landing/raw/SOURCE/..."
}

resource "databricks_catalog" "env" {
  for_each      = toset(var.environments)
  name          = "rpde_${each.key}"
  storage_root  = "${local.lake_url}/rpde_${each.key}"
  comment       = "RailPulse DE ${each.key} catalog"
  force_destroy = true
  depends_on    = [databricks_external_location.lake]
}

resource "databricks_schema" "layer" {
  for_each      = local.catalog_schemas
  catalog_name  = databricks_catalog.env[each.value.env].name
  name          = each.value.layer
  force_destroy = true
}

# Streaming checkpoints and Auto Loader schemas: one managed volume per environment.
resource "databricks_volume" "checkpoints" {
  for_each     = toset(var.environments)
  catalog_name = databricks_catalog.env[each.key].name
  schema_name  = databricks_schema.layer["${each.key}.ops"].name
  name         = "checkpoints"
  volume_type  = "MANAGED"
}

# Serverless 2X-Small: starts in seconds, stops after 5 idle minutes (cost guard).
resource "databricks_sql_endpoint" "dbt" {
  name                      = "rpde-dbt-wh"
  cluster_size              = "2X-Small"
  min_num_clusters          = 1
  max_num_clusters          = 1
  auto_stop_mins            = 5
  enable_serverless_compute = true
  warehouse_type            = "PRO"

  tags {
    custom_tags {
      key   = "project"
      value = "railpulse-de"
    }
  }
}


# Streaming reads Event Hubs (Kafka endpoint) through a UC service credential: the same
# Access Connector identity, which holds Azure Event Hubs Data Receiver on the namespace.
resource "databricks_credential" "eventhubs" {
  name    = "rpde_eventhubs"
  purpose = "SERVICE"
  comment = "Read train-changes from Event Hubs without keys"
  azure_managed_identity {
    access_connector_id = local.az.databricks_access_connector_id
  }
}

# Salt for pseudonymising claims PII in silver (salted SHA-256, Segment 09). Generated once
# and kept in the encrypted remote state, so the same person keeps the same hash on every
# run. Databricks-backed scope: SQL reads it with secret('rpde', 'pii_salt'); only you
# (MANAGE, as creator) and principals granted READ can see it (ADR-0009).
resource "random_password" "pii_salt" {
  length  = 48
  special = false
}

resource "databricks_secret_scope" "rpde" {
  name = "rpde"
}

resource "databricks_secret" "pii_salt" {
  scope        = databricks_secret_scope.rpde.name
  key          = "pii_salt"
  string_value = random_password.pii_salt.result
}
