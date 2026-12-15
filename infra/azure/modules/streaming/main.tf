# Kafka-compatible endpoint (Standard tier) with a schema registry group.
resource "azurerm_eventhub_namespace" "this" {
  name                          = var.name
  resource_group_name           = var.resource_group
  location                      = var.location
  sku                           = "Standard" # Basic has no Kafka endpoint
  capacity                      = 1          # 1 throughput unit = 1 MB/s in, plenty for ~50 stations
  local_authentication_enabled  = false      # Entra ID only, no SAS keys
  minimum_tls_version           = "1.2"
  public_network_access_enabled = true
  tags                          = var.tags
}

# 4 partitions keyed by train id: events of one train stay ordered, 4 consumers can read in parallel.
resource "azurerm_eventhub" "train_changes" {
  name              = "train-changes"
  namespace_id      = azurerm_eventhub_namespace.this.id
  partition_count   = 4
  message_retention = 1 # days; raw zone is the long-term replay source
}

resource "azurerm_eventhub_consumer_group" "bronze" {
  name                = "databricks-bronze"
  namespace_name      = azurerm_eventhub_namespace.this.name
  eventhub_name       = azurerm_eventhub.train_changes.name
  resource_group_name = var.resource_group
}

# One versioned Avro contract shared by producer and consumer.
resource "azurerm_eventhub_namespace_schema_group" "contracts" {
  name                 = "rpde-contracts"
  namespace_id         = azurerm_eventhub_namespace.this.id
  schema_compatibility = "Backward" # new consumers can read old events
  schema_type          = "Avro"
}
